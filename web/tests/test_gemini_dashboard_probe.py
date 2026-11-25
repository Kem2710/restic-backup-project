"""Phép thử tổng hợp đúng dashboard, SDK thật qua transport giả, không API thật."""

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import patch

import httpx2
import pytest
from test_ai import response
from test_gemini_probe import KEY, assert_wire, sdk_transport

from app import gemini_dashboard_probe
from app.ai_schemas import AnalysisResult
from app.services.ai_error_details import rejection_category
from app.services.ai_provider import GeminiProvider, request_spec

pytest_plugins = ("test_gemini_probe", "test_ai")


@pytest.mark.parametrize(
    "message,category",
    [
        ('Invalid JSON payload: Unknown name "response_json_schema".', "unknown_field"),
        ('Cannot find field: "$defs".', "unknown_field"),
        ("The schema is too complex for serving.", "schema_complexity"),
        ("The schema contains too many states.", "schema_complexity"),
        ("JSON schema keyword is not supported.", "unsupported_schema"),
        ("Unsupported schema keyword: additionalProperties.", "unsupported_schema"),
        ("Invalid argument: " + KEY, "invalid_argument_unclassified"),
        (None, "invalid_argument_unclassified"),
    ],
)
def test_closed_categories_do_not_return_raw_error(message, category):
    result = rejection_category(SimpleNamespace(details={"error": {"message": message}}))
    assert result[0] == category
    assert result[1] == ("none" if category == "invalid_argument_unclassified" else "message")
    assert KEY not in str(result)


def test_category_from_structured_description_and_bounded_text():
    error = SimpleNamespace(
        details={
            "error": {
                "details": [
                    {
                        "@type": "type.googleapis.com/google.rpc.BadRequest",
                        "fieldViolations": [
                            {"field": KEY, "description": "Schema is too complex " + KEY}
                        ],
                    }
                ]
            }
        }
    )
    assert rejection_category(error) == ("schema_complexity", "field_description")
    error.details = {"message": "x" * 4096 + " Schema is too complex"}
    assert rejection_category(error) == ("invalid_argument_unclassified", "none")


@pytest.mark.parametrize(
    "mode", ["success", "unknown_field", "schema_complexity", "unsupported_schema", "other"]
)
def test_synthetic_dashboard_request_exact_and_single(probe_settings, tmp_path, capsys, mode):
    chosen = probe_settings.model_copy(update={"ai_model": "gemini-3.1-flash-lite"})
    config = tmp_path / "settings.json"
    config.write_text(chosen.model_dump_json())
    spec = request_spec(gemini_dashboard_probe.synthetic_payload(), chosen)
    files_before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    calls = []
    messages = {
        "unknown_field": "Unknown name responseJsonSchema. " + KEY,
        "schema_complexity": "Schema is too complex for serving. " + KEY,
        "unsupported_schema": "Schema keyword is not supported. " + KEY,
        "other": KEY,
    }

    def handler(request):
        calls.append(1)
        body = assert_wire(request, "application/json", "gemini-3.1-flash-lite")
        assert body["generationConfig"]["responseJsonSchema"] == spec["response_json_schema"]
        assert "responseSchema" not in body["generationConfig"]
        assert body["systemInstruction"]["parts"][0]["text"] == spec["system_instruction"]
        assert json.loads(body["contents"][0]["parts"][0]["text"]) == spec["contents"]
        if mode == "success":
            return httpx2.Response(
                200,
                json={
                    "candidates": [
                        {
                            "content": {
                                "parts": [
                                    {
                                        "text": json.dumps(
                                            response(spec["contents"]), ensure_ascii=False
                                        )
                                    }
                                ]
                            },
                            "finishReason": "STOP",
                        }
                    ]
                },
            )
        return httpx2.Response(
            400,
            json={"error": {"status": "INVALID_ARGUMENT", "code": 400, "message": messages[mode]}},
        )

    with sdk_transport(handler):
        exit_code = gemini_dashboard_probe.main(["--settings", str(config), "--allow-real-api"])
    output = capsys.readouterr()
    data = json.loads(output.out)
    assert calls == [1] and exit_code == (0 if mode == "success" else 1)
    assert data["probe_mode"] == "dashboard_synthetic" and len(data["request_fingerprint"]) == 64
    if mode == "success":
        assert data["result"] == "validated_synthetic_analysis"
        assert "http_status" not in data  # Không tự gán HTTP 200.
    else:
        assert data["http_status"] == 400 and data["provider_reason"] == "INVALID_ARGUMENT"
        assert data["field_paths"] == []
        assert data["rejection_category"] == (
            "invalid_argument_unclassified" if mode == "other" else mode
        )
    assert KEY not in output.out + output.err and "message" not in data
    assert not chosen.runtime_dir.exists()
    assert files_before == {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}


def test_synthetic_probe_never_reads_without_confirmation(capsys):
    with (
        patch("app.gemini_dashboard_probe.read_key") as read,
        patch("google.genai.Client") as client,
    ):
        code = gemini_dashboard_probe.main(["--settings", "/does-not-exist/settings.json"])
    assert code == 64 and json.loads(capsys.readouterr().out)["code"] == "confirmation_required"
    read.assert_not_called()
    client.assert_not_called()


def test_provider_legacy_schema_transform_is_not_the_json_schema_path(probe_settings):
    payload = gemini_dashboard_probe.synthetic_payload()
    legacy = request_spec(payload, probe_settings)
    legacy.pop("response_json_schema")
    # Phép so sánh legacy giữ schema backend gốc, không phụ thuộc giản lược provider.
    legacy["response_schema"] = AnalysisResult.model_json_schema()
    calls = []

    def handler(request):
        body = assert_wire(request, "application/json")
        schema = body["generationConfig"]["responseSchema"]
        calls.append(schema)
        assert "responseJsonSchema" not in body["generationConfig"]
        return httpx2.Response(200, json={"candidates": [{"content": {"parts": [{"text": "{}"}]}}]})

    with (
        patch("app.services.ai_provider.request_spec", return_value=legacy),
        sdk_transport(handler),
    ):
        asyncio.run(GeminiProvider().generate(probe_settings, KEY, payload))
    assert len(calls) == 1
    assert "$defs" not in json.dumps(calls[0]) and "$ref" not in json.dumps(calls[0])
    assert calls[0]["properties"]["observations"]["max_items"] == 12
    assert calls[0]["additional_properties"] is False
    assert calls[0]["property_ordering"]
    assert AnalysisResult.model_json_schema()["additionalProperties"] is False


def test_changed_request_components_match_actual_fingerprint_warning(ai_demo):
    from test_ai import preview, send

    from app.models import AIAnalysis

    client, settings, db, job, fake = ai_demo
    saved = send(client, job).json()
    with db.sessions.begin() as session:
        row = session.get(AIAnalysis, saved["id"])
        old = json.loads(row.request_json)
        old.pop("automatic_continuation")
        row.request_json = json.dumps(old)
        row.fingerprint = "a" * 64
    result = client.get("/api/ai/analyses/" + saved["id"]).json()
    assert result["evidence_changed"] and result["changed_components"] == ["automatic_continuation"]
    assert preview(client, job)["changed_components"] == ["automatic_continuation"]
    assert result["state"] == saved["state"] and len(fake.calls) == 1


def test_timeout_history_is_separate_from_request_change_warning(ai_demo):
    from test_ai import send

    from app.services.ai_evidence import changed_components

    client, settings, db, job, fake = ai_demo
    fake.mode = "timeout"
    saved = send(client, job).json()
    assert saved["error_code"] == "timeout"
    old_request = saved["request"]
    new_request = {**old_request, "max_output_tokens": 1024}
    assert changed_components(old_request, new_request, "v1", "v1") == ["max_output_tokens"]
    result = client.get("/api/ai/analyses/" + saved["id"]).json()
    assert not result["evidence_changed"] and result["changed_components"] == []
    assert result["error_code"] == "timeout" and result["state"] == "failed"
    assert len(fake.calls) == 1


def test_synthetic_probe_keeps_backend_validation(ai_demo):
    from unittest.mock import AsyncMock

    client, settings, db, job, fake = ai_demo
    payload = gemini_dashboard_probe.synthetic_payload()
    invalid = response(payload)
    invalid["observations"][0]["evidence_ids"] = ["E999"]
    with patch(
        "app.gemini_dashboard_probe.GeminiProvider.generate",
        new=AsyncMock(return_value=json.dumps(invalid)),
    ) as call:
        result = asyncio.run(gemini_dashboard_probe.run(settings, KEY))
    assert result["outcome"] == "failed" and result["code"] == "invalid_response"
    assert call.await_count == 1
