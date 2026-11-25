"""Schema provider gọn, backend vẫn nghiêm ngặt; transport và key đều giả."""

import copy
import json
from types import SimpleNamespace
from unittest.mock import patch

import httpx2
import pytest
from test_ai import preview, send
from test_gemini_probe import assert_wire, sdk_transport

from app.ai_schemas import AnalysisResult
from app.services.ai_error_details import rejection_category
from app.services.ai_provider import GeminiProvider, ProviderFailure, validate_output
from app.services.ai_provider_schema import OMITTED_CONSTRAINTS, provider_result_schema

pytest_plugins = ("test_ai",)
KEY = "synthetic-schema-key-only"


def nodes(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from nodes(child)
    elif isinstance(value, list):
        for child in value:
            yield from nodes(child)


def structure(value):
    if isinstance(value, dict):
        return {
            k: structure(v)
            for k, v in value.items()
            if k not in OMITTED_CONSTRAINTS | {"description"}
        }
    if isinstance(value, list):
        return [structure(v) for v in value]
    return value


def valid_result():
    return {
        "summary": "Cần đối chiếu bằng chứng tại máy chủ.",
        "observations": [{"text": "Đã ghi nhận tác vụ.", "evidence_ids": ["E1"]}],
        "possible_causes": [],
        "suggested_checks": [
            {
                "check": "review_job",
                "purpose": "Đọc kết quả.",
                "expected": "Đối chiếu thời điểm.",
                "evidence_ids": ["E1"],
            }
        ],
        "limitations": ["Chỉ dựa trên bằng chứng đã gửi."],
        "insufficient_evidence": False,
    }


def test_only_grammar_bounds_and_titles_are_simplified():
    backend = AnalysisResult.model_json_schema()
    saved = copy.deepcopy(backend)
    schema = provider_result_schema()
    assert all(not OMITTED_CONSTRAINTS.intersection(node) for node in nodes(schema))
    assert structure(schema) == structure(backend)
    assert schema["additionalProperties"] is False
    assert (
        schema["$defs"]["SuggestedCheck"]["properties"]["check"]["enum"]
        == (backend["$defs"]["SuggestedCheck"]["properties"]["check"]["enum"])
    )
    assert "12" in schema["properties"]["observations"]["description"]
    assert backend == saved == AnalysisResult.model_json_schema()
    assert backend["properties"]["observations"]["maxItems"] == 12
    assert backend["properties"]["summary"]["maxLength"] == 1600
    schema["properties"]["summary"]["type"] = "number"
    assert provider_result_schema()["properties"]["summary"]["type"] == "string"


@pytest.mark.parametrize(
    "message", [None, "Bad request", "HTTP 400 INVALID_ARGUMENT", "Invalid JSON"]
)
def test_400_alone_is_not_classified_as_complexity(message):
    error = SimpleNamespace(details={"error": {"code": 400, "message": message}})
    assert rejection_category(error) == ("invalid_argument_unclassified", "none")


def test_schema_complexity_requires_relevant_message():
    error = SimpleNamespace(
        details={"error": {"code": 400, "message": "Schema is too complex for serving."}}
    )
    assert rejection_category(error) == ("schema_complexity", "message")


@pytest.mark.parametrize(
    "field,value",
    [
        (("summary",), "x" * 1601),
        (("summary",), ""),
        (("observations",), [{"text": "a", "evidence_ids": ["E1"]}] * 13),
        (("possible_causes",), [{"text": "a", "evidence_ids": ["E1"]}] * 7),
        (("suggested_checks",), valid_result()["suggested_checks"] * 9),
        (("limitations",), ["a"] * 9),
        (("limitations",), []),
        (("limitations",), ["x" * 1001]),
        (("limitations",), [""]),
        (("observations", 0, "text"), "x" * 1201),
        (("observations", 0, "text"), ""),
        (("observations", 0, "evidence_ids"), ["E1"] * 13),
        (("observations", 0, "evidence_ids"), []),
        (("suggested_checks", 0, "purpose"), "x" * 801),
        (("suggested_checks", 0, "expected"), "x" * 801),
        (("suggested_checks", 0, "check"), "execute_command"),
        (("observations", 0, "evidence_ids"), ["E999"]),
        (("suggested_checks", 0, "evidence_ids"), ["E999"]),
        (("possible_causes",), [{"text": "a", "evidence_ids": ["E999"]}]),
        (("insufficient_evidence",), "false"),
        (("observations",), "không phải mảng"),
        (("summary",), 3),
        (("unexpected",), True),
        (("observations", 0, "unexpected"), True),
        (("summary",), "sudo restic unlock"),
        (("summary",), "Xác suất 99%"),
        (("summary",), KEY),
    ],
)
def test_backend_rejects_all_constraints_omitted_from_provider_and_safety(field, value):
    data = valid_result()
    target = data
    for step in field[:-1]:
        target = target[step]
    target[field[-1]] = value
    payload = {
        "evidence": [{"id": "E1"}],
        "purpose": "incident_review",
        "sufficient_evidence": True,
    }
    with pytest.raises(ProviderFailure) as error:
        validate_output(
            json.dumps(data, ensure_ascii=False),
            payload,
            SimpleNamespace(ai_output_limit_bytes=65536),
            KEY,
        )
    assert error.value.code == "invalid_response"


def test_success_and_insufficient_rules_not_relaxed_or_filled():
    settings = SimpleNamespace(ai_output_limit_bytes=24576)
    payload = {"evidence": [{"id": "E1"}], "purpose": "review_success", "sufficient_evidence": True}
    data = valid_result()
    assert validate_output(json.dumps(data), payload, settings, KEY) == data
    data["possible_causes"] = [{"text": "Có thể có sự cố.", "evidence_ids": ["E1"]}]
    with pytest.raises(ProviderFailure):
        validate_output(json.dumps(data), payload, settings, KEY)
    payload.update(purpose="incident_review", sufficient_evidence=False)
    data["insufficient_evidence"] = True
    with pytest.raises(ProviderFailure):
        validate_output(json.dumps(data), payload, settings, KEY)
    data["possible_causes"] = []
    assert validate_output(json.dumps(data), payload, settings, KEY) == data
    data["insufficient_evidence"] = False
    with pytest.raises(ProviderFailure):
        validate_output(json.dumps(data), payload, settings, KEY)
    data.pop("summary")
    with pytest.raises(ProviderFailure):
        validate_output(json.dumps(data), payload, settings, KEY)
    with pytest.raises(ProviderFailure):
        validate_output("x" * 24577, payload, settings, KEY)


def test_wire_schema_preview_fingerprint_and_duplicates(ai_demo):
    client, settings, db, job, fake = ai_demo
    client.app.state.ai_provider = GeminiProvider()
    before = preview(client, job)
    calls = []

    def handler(request):
        body = assert_wire(request, "application/json", settings.ai_model)
        wire_schema = body["generationConfig"]["responseJsonSchema"]
        assert wire_schema == before["request"]["response_json_schema"] == provider_result_schema()
        assert all(not OMITTED_CONSTRAINTS.intersection(node) for node in nodes(wire_schema))
        assert (
            body["systemInstruction"]["parts"][0]["text"] == before["request"]["system_instruction"]
        )
        calls.append(1)
        data = valid_result()
        data["insufficient_evidence"] = not before["payload"]["sufficient_evidence"]
        return httpx2.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {"parts": [{"text": json.dumps(data, ensure_ascii=False)}]},
                        "finishReason": "STOP",
                    }
                ]
            },
        )

    old_request = {**before["request"], "response_json_schema": AnalysisResult.model_json_schema()}
    with patch("app.services.ai_evidence.request_spec", return_value=old_request):
        old_preview = preview(client, job)
    assert old_preview["fingerprint"] != before["fingerprint"]
    with sdk_transport(handler):
        assert (
            send(client, job, {"confirmation_fingerprint": old_preview["fingerprint"]}).status_code
            == 409
        )
        saved = send(client, job).json()
        duplicate = send(client, job).json()
    assert saved["state"] == "succeeded" and duplicate["id"] == saved["id"]
    assert saved["request"] == before["request"] and calls == [1]


def test_old_failed_analysis_and_request_are_preserved_after_schema_change(ai_demo):
    from app.models import AIAnalysis

    client, settings, db, job, fake = ai_demo
    fake.mode = "quota"
    with patch(
        "app.services.ai_provider.provider_result_schema",
        return_value=AnalysisResult.model_json_schema(),
    ):
        old = send(client, job).json()
    with db.sessions() as session:
        row = session.get(AIAnalysis, old["id"])
        before = (row.state, row.error_code, row.finished_at, row.request_json, row.fingerprint)
    shown = client.get("/api/ai/analyses/" + old["id"]).json()
    assert shown["state"] == "failed" and shown["error_code"] == "quota"
    assert shown["evidence_changed"] and shown["changed_components"] == ["response_json_schema"]
    assert shown["request"] == old["request"] and len(fake.calls) == 1
    with db.sessions() as session:
        row = session.get(AIAnalysis, old["id"])
        assert before == (
            row.state,
            row.error_code,
            row.finished_at,
            row.request_json,
            row.fingerprint,
        )
