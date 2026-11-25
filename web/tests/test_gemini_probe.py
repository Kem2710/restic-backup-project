"""SDK thật qua MockTransport; chỉ key tổng hợp, không server hoặc mạng thật."""

import asyncio
import base64
import json
from contextlib import contextmanager
from unittest.mock import patch

import httpx2
import pytest
from google import genai

from app import gemini_probe
from app.services.ai_provider import GeminiProvider, ProviderFailure
from app.settings import Settings

KEY = "synthetic-probe-key-never-real"


@pytest.fixture
def probe_settings(tmp_path):
    config = tmp_path / "config.json"
    config.write_text(
        json.dumps({"sources": [str(tmp_path / "source")], "repository": "/test/repo"})
    )
    key = tmp_path / "private.key"
    key.write_text(KEY)
    key.chmod(0o600)
    return Settings(
        account_home=tmp_path / "account",
        backup_config=config,
        backup_state=tmp_path / "state/backupctl",
        runtime_dir=tmp_path / "runtime",
        ai_key_file=key,
        ai_model="gemini-3.8-flash",
    )


@contextmanager
def sdk_transport(handler):
    constructor = genai.Client

    def intercepted(**kwargs):
        options = kwargs["http_options"]
        assert options.api_version == "v1"
        assert options.base_url == "https://generativelanguage.googleapis.com"
        assert options.timeout == 45000 and options.retry_options.attempts == 1
        assert options.client_args == {"trust_env": False}
        assert options.async_client_args["trust_env"] is False
        assert set(options.async_client_args) <= {"trust_env", "event_hooks"}
        if "event_hooks" in options.async_client_args:
            assert len(options.async_client_args["event_hooks"]["response"]) == 1
        options.async_client_args = {
            **options.async_client_args,
            "transport": httpx2.MockTransport(handler),
        }
        # Chặn cả transport đồng bộ nếu SDK bất ngờ sử dụng nó.
        options.client_args = {"trust_env": False, "transport": httpx2.MockTransport(handler)}
        return constructor(**kwargs)

    with patch("google.genai.Client", side_effect=intercepted):
        yield


def assert_wire(request, mime, model="gemini-3.8-flash"):
    assert request.url.host == "generativelanguage.googleapis.com"
    assert request.url.path == f"/v1/models/{model}:generateContent"
    assert request.headers["X-Server-Timeout"] == "45"
    assert request.extensions["timeout"] == {
        "connect": 45.0,
        "read": 45.0,
        "write": 45.0,
        "pool": 45.0,
    }
    body = json.loads(request.content)
    config = body["generationConfig"]
    assert config["maxOutputTokens"] == 2048
    assert config["responseMimeType"] == mime
    assert "thinkingConfig" not in config
    assert not body.get("tools")
    return body


@pytest.mark.parametrize("status", [200, 403, 503, 504, "read_timeout"])
def test_probe_real_sdk_one_request_and_safe_output(probe_settings, tmp_path, capsys, status):
    calls = []

    def handler(request):
        calls.append(1)
        body = assert_wire(request, "text/plain")
        assert body["contents"][0]["parts"] == [{"text": gemini_probe.PROMPT}]
        assert "responseJsonSchema" not in body["generationConfig"]
        assert "systemInstruction" not in body
        if status == "read_timeout":
            raise httpx2.ReadTimeout(KEY)
        if status != 200:
            return httpx2.Response(status, json={"error": {"code": status, "message": KEY}})
        return httpx2.Response(
            200,
            json={"candidates": [{"content": {"role": "model", "parts": [{"text": "OK"}]}}]},
        )

    config = tmp_path / "settings.json"
    config.write_text(probe_settings.model_dump_json())
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    with sdk_transport(handler):
        code = gemini_probe.main(["--settings", str(config), "--allow-real-api"])
    output = capsys.readouterr()
    result = json.loads(output.out)
    assert len(calls) == 1, result
    assert KEY not in output.out + output.err
    assert "chi phí" in output.err and result["elapsed_ms"] >= 0
    if status == 200:
        assert code == 0 and result["result"] == "OK"
    else:
        assert code == 1 and result["outcome"] == "failed"
        if status == "read_timeout":
            assert result["code"] == "read_timeout" and "http_status" not in result
        else:
            assert result["http_status"] == status
            assert result["exception_type"] == ("ClientError" if status == 403 else "ServerError")
    assert before == {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    assert not probe_settings.runtime_dir.exists()


def test_application_schema_is_serialized_by_real_sdk_and_504_not_retried(probe_settings):
    calls = []

    def handler(request):
        calls.append(1)
        body = assert_wire(request, "application/json")
        schema = body["generationConfig"]["responseJsonSchema"]
        assert schema["additionalProperties"] is False
        assert "possible_causes" in schema["properties"]
        assert "systemInstruction" in body
        return httpx2.Response(504, json={"error": {"code": 504, "message": KEY}})

    with sdk_transport(handler), pytest.raises(ProviderFailure) as caught:
        asyncio.run(GeminiProvider().generate(probe_settings, KEY, {"evidence": []}))
    assert calls == [1]
    assert caught.value.code == "timeout" and caught.value.sdk_status == 504
    assert caught.value.exception_type == "ServerError"
    assert KEY not in str(caught.value)


def test_missing_confirmation_never_reads_settings_key_or_calls_sdk(capsys):
    with patch("app.gemini_probe.read_key") as read, patch("google.genai.Client") as client:
        code = gemini_probe.main(["--settings", "/nonexistent/settings.json"])
    assert code == 64
    assert json.loads(capsys.readouterr().out)["code"] == "confirmation_required"
    read.assert_not_called()
    client.assert_not_called()


def test_probe_does_not_print_arbitrary_model_output(probe_settings, capsys, tmp_path):
    def handler(request):
        return httpx2.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": KEY + " headers=private"}]}}]},
        )

    config = tmp_path / "settings.json"
    config.write_text(probe_settings.model_dump_json())
    with sdk_transport(handler):
        assert gemini_probe.main(["--settings", str(config), "--allow-real-api"]) == 1
    output = capsys.readouterr()
    assert json.loads(output.out)["code"] == "unexpected_output"
    assert KEY not in output.out + output.err and "headers=private" not in output.out


def test_probe_outer_deadline_is_distinct_and_cancels_once(probe_settings):
    from unittest.mock import AsyncMock

    async def pending(*args):
        await asyncio.Event().wait()

    chosen = probe_settings.model_copy(update={"ai_timeout_seconds": 1})
    with patch("app.gemini_probe.text_request", new=AsyncMock(side_effect=pending)) as call:
        original = asyncio.wait_for

        async def shortened(awaitable, budget):
            assert budget == 6
            return await original(awaitable, timeout=0.01)

        with patch("app.gemini_probe.asyncio.wait_for", side_effect=shortened):
            result = asyncio.run(gemini_probe.run_probe(chosen, KEY))
    assert result["code"] == "probe_deadline" and "http_status" not in result
    assert call.await_count == 1


def test_probe_missing_key_never_constructs_client(probe_settings, tmp_path, capsys):
    config = tmp_path / "settings.json"
    config.write_text(
        probe_settings.model_copy(
            update={"ai_key_file": tmp_path / "missing.key"}
        ).model_dump_json()
    )
    with patch("google.genai.Client") as client:
        assert gemini_probe.main(["--settings", str(config), "--allow-real-api"]) == 1
    result = json.loads(capsys.readouterr().out)
    assert result["outcome"] == "not_sent" and result["code"] == "key_missing"
    client.assert_not_called()


def test_probe_invalid_settings_never_prints_rejected_value(tmp_path, capsys):
    config = tmp_path / "settings.json"
    config.write_text(json.dumps({"ai_timeout_seconds": KEY}))
    with patch("app.gemini_probe.read_key") as read, patch("google.genai.Client") as client:
        assert gemini_probe.main(["--settings", str(config), "--allow-real-api"]) == 1
    output = capsys.readouterr()
    assert KEY not in output.out + output.err
    assert json.loads(output.out)["code"] == "probe_error"
    read.assert_not_called()
    client.assert_not_called()


def fake_response(mode):
    parts = [{"text": "OK"}]
    finish = "STOP"
    feedback = None
    usage = {"promptTokenCount": 8, "candidatesTokenCount": 1, "thoughtsTokenCount": 3}
    if mode == "whitespace":
        parts = [{"text": "\n OK \t"}]
    elif mode == "whitespace_only":
        parts = [{"text": "\n \t"}]
    elif mode == "empty_text":
        parts = [{"text": ""}]
    elif mode in {"no_parts", "no_candidates", "blocked_prompt"}:
        parts = []
    elif mode == "thinking_only":
        # Chữ OK nằm trong suy nghĩ phải bị SDK bỏ khỏi response.text.
        parts = [{"text": "OK", "thought": True}]
    elif mode == "mixed_thinking_answer":
        parts = [{"text": KEY, "thought": True}, {"text": " OK "}]
    elif mode == "max_tokens":
        parts = [{"text": KEY, "thought": True}]
        finish = "MAX_TOKENS"
        usage = {"promptTokenCount": 8, "candidatesTokenCount": 0, "thoughtsTokenCount": 2048}
    elif mode == "max_tokens_with_ok":
        finish = "MAX_TOKENS"
    elif mode == "blocked_candidate":
        parts, finish = [], "SAFETY"
    elif mode == "unknown_finish":
        finish = KEY
    elif mode == "continuation":
        parts, finish = [], "CONTINUATION"
    elif mode == "unknown_block":
        feedback = {"blockReason": KEY, "blockReasonMessage": KEY}
    if mode in {"blocked_prompt", "blocked_with_ok"}:
        feedback = {"blockReason": "SAFETY", "blockReasonMessage": KEY}
        usage = None
    candidates = [{"content": {"role": "model", "parts": parts}, "finishReason": finish}]
    if mode == "continuation":
        candidates[0]["continuationToken"] = base64.b64encode(KEY.encode()).decode("ascii")
    if mode in {"no_candidates", "blocked_prompt"}:
        candidates = []
    elif mode == "second_candidate_ok":
        candidates[0]["content"]["parts"] = []
        candidates.append({"content": {"parts": [{"text": "OK"}]}, "finishReason": "STOP"})
    return {"candidates": candidates, "promptFeedback": feedback, "usageMetadata": usage}


@pytest.mark.parametrize(
    "mode,success",
    [
        ("ok", True),
        ("whitespace", True),
        ("whitespace_only", False),
        ("empty_text", False),
        ("no_parts", False),
        ("no_candidates", False),
        ("thinking_only", False),
        ("mixed_thinking_answer", True),
        ("max_tokens", False),
        ("max_tokens_with_ok", False),
        ("blocked_prompt", False),
        ("blocked_candidate", False),
        ("blocked_with_ok", False),
        ("unknown_finish", False),
        ("unknown_block", False),
        ("second_candidate_ok", False),
        ("continuation", False),
    ],
)
def test_probe_safe_response_diagnostics(probe_settings, tmp_path, capsys, mode, success):
    chosen = probe_settings.model_copy(update={"ai_model": "gemini-3.1-flash-lite"})
    config = tmp_path / "settings.json"
    config.write_text(chosen.model_dump_json())
    calls = []

    def handler(request):
        calls.append(1)
        assert_wire(request, "text/plain", "gemini-3.1-flash-lite")
        return httpx2.Response(200, json=fake_response(mode))

    with sdk_transport(handler):
        exit_code = gemini_probe.main(["--settings", str(config), "--allow-real-api"])
    output = capsys.readouterr()
    result = json.loads(output.out)
    assert exit_code == (0 if success else 1)
    assert (result["outcome"] == "success") is success
    assert result.get("http_status") == 200 and result["http_status_source"] == "http_client", (
        result
    )
    assert calls == [1]
    diag = result["diagnostics"]
    assert diag["sdk_returned"] is True
    assert diag["candidate_count"] == (
        0
        if mode in {"no_candidates", "blocked_prompt"}
        else 2
        if mode == "second_candidate_ok"
        else 1
    )
    assert diag["has_text"] is (
        mode
        not in {
            "empty_text",
            "no_parts",
            "no_candidates",
            "thinking_only",
            "max_tokens",
            "blocked_prompt",
            "blocked_candidate",
            "second_candidate_ok",
            "continuation",
        }
    )
    if mode == "whitespace":
        assert diag["text_length"] == 6 and diag["ok_after_strip"]
    elif mode == "empty_text":
        assert not diag["text_is_none"] and diag["text_length"] == 0
    elif mode in {"thinking_only", "max_tokens"}:
        assert diag["has_thought_parts"] and diag["text_is_none"]
        assert not diag["ok_after_strip"]
    elif mode == "max_tokens_with_ok":
        assert diag["ok_after_strip"] and diag["finish_reason"] == "MAX_TOKENS"
    if mode == "max_tokens":
        assert diag["finish_reason"] == "MAX_TOKENS"
        assert diag["thinking_token_count"] == 2048 and diag["output_token_count"] == 0
    if mode in {"blocked_prompt", "blocked_with_ok"}:
        assert diag["block_reason"] == "SAFETY" and diag["prompt_token_count"] is None
    if mode == "unknown_finish":
        assert diag["finish_reason"] == "UNKNOWN"
    if mode == "unknown_block":
        assert diag["block_reason"] == "UNKNOWN"
    assert KEY not in output.out + output.err
    assert set(diag) == {
        "sdk_returned",
        "candidate_count",
        "finish_reason",
        "text_is_none",
        "has_text",
        "text_length",
        "ok_after_strip",
        "ok_case_insensitive",
        "ok_with_period",
        "ok_with_surrounding_pair",
        "has_thought_parts",
        "prompt_token_count",
        "output_token_count",
        "thinking_token_count",
        "block_reason",
    }


def test_probe_metadata_absent_and_invalid_values_are_not_invented():
    from google.genai import types

    response = types.GenerateContentResponse(
        candidates=[types.Candidate(content=types.Content(parts=[types.Part(text="OK")]))]
    )
    result = gemini_probe.summarize_response(response)
    assert result["http_status_source"] == "unavailable" and "http_status" not in result
    assert result["diagnostics"]["finish_reason"] == "NOT_PROVIDED"
    for field in ["prompt_token_count", "output_token_count", "thinking_token_count"]:
        assert result["diagnostics"][field] is None
    for value in [True, -1, 10**13, KEY, None]:
        assert gemini_probe.token_count(value) is None


@pytest.mark.parametrize("text", ["ok", "Ok", "OK.", "ok.", '"OK"', "'OK'", "(OK)", "[OK]"])
def test_comparison_flags_never_relax_probe_success(text):
    from google.genai import types

    response = types.GenerateContentResponse(
        candidates=[
            types.Candidate(
                content=types.Content(parts=[types.Part(text=text)]), finish_reason="STOP"
            )
        ]
    )
    result = gemini_probe.summarize_response(response, 200)
    assert result["outcome"] == "failed" and result["code"] == "unexpected_output"
    diag = result["diagnostics"]
    assert not diag["ok_after_strip"]
    assert any(
        diag[field]
        for field in ["ok_case_insensitive", "ok_with_period", "ok_with_surrounding_pair"]
    )
    assert "result" not in result
