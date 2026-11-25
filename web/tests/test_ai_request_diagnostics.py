"""So sánh GenerateContent sau SDK và lỗi đóng; không dữ liệu/key thật hoặc API thật."""

import asyncio
import base64
import json
from types import SimpleNamespace
from unittest.mock import patch

import httpx2
import pytest
from test_ai import diagnostic_records, preview, response, send
from test_gemini_probe import KEY, assert_wire, sdk_transport

from app import gemini_probe
from app.services.ai_diagnostics import emit
from app.services.ai_error_details import filtered_error, safe_field
from app.services.ai_provider import GeminiProvider, request_spec

pytest_plugins = ("test_ai",)


def error_body(field="generation_config.response_json_schema.properties[summary].maxLength"):
    return {
        "error": {
            "code": 400,
            "status": "INVALID_ARGUMENT",
            "message": KEY,
            "details": [
                {
                    "@type": "type.googleapis.com/google.rpc.BadRequest",
                    "fieldViolations": [{"field": field, "description": KEY}],
                },
                {
                    "@type": "type.googleapis.com/google.rpc.ErrorInfo",
                    "reason": "INVALID_ARGUMENT",
                    "metadata": {"private": KEY},
                    "domain": KEY,
                },
            ],
        }
    }


@pytest.mark.parametrize(
    "value,expected",
    [
        (
            "generationConfig.responseJsonSchema.properties['summary'].maxLength",
            "generation_config.response_json_schema.properties.summary.maxLength",
        ),
        (
            "generation_config.response_schema.properties[observations].maxItems",
            "generation_config.response_schema.properties.observations.maxItems",
        ),
        (
            "generation_config.response_json_schema.required[0]",
            "generation_config.response_json_schema.required[]",
        ),
        ("generation_config.response_json_schema.properties['" + KEY + "']", "UNKNOWN"),
        ("contents[0].parts[0].text", "UNKNOWN"),
        ("/home/private/key", "UNKNOWN"),
        ("generation_config.max_output_tokens " + KEY, "UNKNOWN"),
        (None, "UNKNOWN"),
    ],
)
def test_safe_field_only_known_configuration_paths(value, expected):
    assert safe_field(value) == expected


def test_filtered_error_never_parses_message_or_leaks_unknown_fields():
    body = error_body(KEY)
    body["error"]["details"][1]["reason"] = KEY
    reason, fields = filtered_error(SimpleNamespace(details=body))
    assert reason == "UNKNOWN" and fields == ["UNKNOWN"]
    assert KEY not in json.dumps({"reason": reason, "fields": fields})
    for details in [None, [], {"error": None}, {"details": None}, {"error": {"details": KEY}}]:
        reason, fields = filtered_error(SimpleNamespace(details=details))
        assert reason == "NOT_PROVIDED" and fields == []
    # Message chứa một field hợp lệ cũng không được suy ra field lỗi từ prose.
    assert filtered_error(
        SimpleNamespace(details={"message": "generation_config.max_output_tokens"})
    ) == ("NOT_PROVIDED", [])


def test_log_filters_job_reason_and_fields_again(caplog):
    emit("provider_failed", identifier=KEY, job_id=KEY, reason=KEY, field_paths=[KEY, {}])
    record = diagnostic_records(caplog)[0]
    assert record["field_paths"] == ["UNKNOWN", "UNKNOWN"]
    assert "job_id" not in record and "provider_reason" not in record
    assert KEY not in caplog.text


def test_wire_probe_and_dashboard_use_generate_content_and_preview_matches(ai_demo):
    client, settings, db, job, fake = ai_demo
    chosen = settings.model_copy(update={"ai_model": "gemini-3.1-flash-lite"})
    client.app.state.settings = chosen
    before = preview(client, job)
    calls = []

    def handler(request):
        body = assert_wire(
            request, "text/plain" if not calls else "application/json", "gemini-3.1-flash-lite"
        )
        calls.append(body)
        if len(calls) == 1:
            parts = [{"text": "OK"}]
        else:
            spec = before["request"]
            assert json.loads(body["contents"][0]["parts"][0]["text"]) == spec["contents"]
            assert body["systemInstruction"]["parts"][0]["text"] == spec["system_instruction"]
            assert body["generationConfig"]["responseJsonSchema"] == spec["response_json_schema"]
            assert body["generationConfig"]["responseJsonSchema"]["$defs"]
            parts = [{"text": json.dumps(response(spec["contents"]), ensure_ascii=False)}]
        return httpx2.Response(
            200, json={"candidates": [{"content": {"parts": parts}, "finishReason": "STOP"}]}
        )

    client.app.state.ai_provider = GeminiProvider()
    with sdk_transport(handler):
        assert asyncio.run(gemini_probe.text_request(chosen, KEY))["result"] == "OK"
        result = send(client, job).json()
    assert result["state"] == "succeeded" and len(calls) == 2
    assert "systemInstruction" not in calls[0]
    assert "responseJsonSchema" not in calls[0]["generationConfig"]
    assert (
        before["request"]
        == preview(client, job)["request"]
        == request_spec(before["payload"], chosen)
    )
    assert before["fingerprint"] == preview(client, job)["fingerprint"]


def test_real_sdk_400_records_reason_field_and_correct_ids_without_raw_content(ai_demo, caplog):
    client, settings, db, job, fake = ai_demo
    calls = []
    before = client.get("/api/jobs/" + job).json()
    client.app.state.ai_provider = GeminiProvider()

    def handler(request):
        calls.append(1)
        return httpx2.Response(400, json=error_body())

    # SDK fake error message & metadata chứa key tổng hợp. Không được xuất ở bất kỳ log nào.
    with sdk_transport(handler):
        result = send(client, job).json()
    assert result["state"] == "failed" and result["error_code"] == "provider_rejected"
    assert result["finished_at"] is not None and calls == [1]
    record = next(r for r in diagnostic_records(caplog) if r["stage"] == "provider_failed")
    assert record["analysis_id"] == result["id"] and record["job_id"] == job
    assert record["sdk_status"] == 400 and record["provider_reason"] == "INVALID_ARGUMENT"
    assert record["field_paths"] == [
        "generation_config.response_json_schema.properties.summary.maxLength"
    ]
    assert KEY not in caplog.text
    assert "private" not in caplog.text and "description" not in caplog.text
    assert client.get("/api/jobs/" + job).json() == before
    assert send(client, job).json()["id"] == result["id"] and calls == [1]


def test_malformed_sdk_details_still_finish_as_rejected(ai_demo):
    from unittest.mock import AsyncMock

    from google.genai import errors

    client, settings, db, job, fake = ai_demo
    client.app.state.ai_provider = GeminiProvider()
    context = AsyncMock()
    model = SimpleNamespace(
        generate_content=AsyncMock(
            side_effect=errors.ClientError(400, {"error": {"details": None, "message": KEY}})
        )
    )
    context.__aenter__.return_value = SimpleNamespace(models=model)
    with patch("google.genai.Client", return_value=SimpleNamespace(aio=context)):
        http_response = send(client, job)
        assert http_response.status_code == 200, http_response.text
        result = http_response.json()
    assert result["state"] == "failed" and result["error_code"] == "provider_rejected"
    assert model.generate_content.await_count == 1


def test_dashboard_disables_sdk_continuation_and_preview_contains_flag(ai_demo):
    client, settings, db, job, fake = ai_demo
    client.app.state.ai_provider = GeminiProvider()
    assert preview(client, job)["request"]["automatic_continuation"] is False
    calls = []

    def handler(request):
        calls.append(1)
        assert len(calls) == 1, "Không tự gọi request nối tiếp."
        return httpx2.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {"parts": []},
                        "finishReason": "CONTINUATION",
                        "continuationToken": base64.b64encode(KEY.encode()).decode("ascii"),
                    }
                ]
            },
        )

    with sdk_transport(handler):
        saved = send(client, job).json()
    assert saved["state"] == "failed" and saved["error_code"] == "invalid_response"
    assert saved["request"]["automatic_continuation"] is False and calls == [1]


def test_new_request_option_changes_confirmation_fingerprint(ai_demo):
    client, settings, db, job, fake = ai_demo
    current = preview(client, job)
    old = dict(current["request"])
    old.pop("automatic_continuation")
    with patch("app.services.ai_evidence.request_spec", return_value=old):
        previous = preview(client, job)
    assert previous["fingerprint"] != current["fingerprint"]
    assert (
        send(client, job, {"confirmation_fingerprint": previous["fingerprint"]}).status_code == 409
    )
    assert fake.calls == []
