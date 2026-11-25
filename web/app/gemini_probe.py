"""Một lần gọi Gemini do người dùng xác nhận; không khởi tạo ứng dụng hoặc database."""

import argparse
import asyncio
import json
import logging
import sys
import time
import warnings
from contextlib import contextmanager
from pathlib import Path

import httpx2

from .services.ai_diagnostics import exception_type
from .services.ai_provider import ProviderFailure, read_key
from .settings import Settings

PROMPT = "Reply with exactly OK."
FINISH_REASONS = frozenset(
    {
        "FINISH_REASON_UNSPECIFIED",
        "STOP",
        "MAX_TOKENS",
        "SAFETY",
        "RECITATION",
        "LANGUAGE",
        "OTHER",
        "BLOCKLIST",
        "PROHIBITED_CONTENT",
        "SPII",
        "MALFORMED_FUNCTION_CALL",
        "IMAGE_SAFETY",
        "IMAGE_PROHIBITED_CONTENT",
        "IMAGE_OTHER",
        "NO_IMAGE",
        "IMAGE_RECITATION",
        "UNEXPECTED_TOOL_CALL",
        "TOO_MANY_TOOL_CALLS",
        "MISSING_THOUGHT_SIGNATURE",
        "MALFORMED_RESPONSE",
        "ESCALATION",
        "PUP_LIMITED_DISABLED",
        "CONTINUATION",
        "MODEL_ARMOR",
    }
)
BLOCK_REASONS = frozenset(
    {
        "BLOCKED_REASON_UNSPECIFIED",
        "SAFETY",
        "OTHER",
        "BLOCKLIST",
        "PROHIBITED_CONTENT",
        "IMAGE_SAFETY",
        "MODEL_ARMOR",
        "JAILBREAK",
    }
)


@contextmanager
def quiet_sdk():
    previous = logging.root.manager.disable
    logging.disable(logging.CRITICAL)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            yield
    finally:
        logging.disable(previous)


def failure(code, error, status=None):
    result = {"outcome": "failed", "code": code, "exception_type": exception_type(error)}
    if type(status) is int and 100 <= status <= 599:
        result["http_status"] = status
    return result


def allowed_reason(value, allowed):
    if value is None:
        return "NOT_PROVIDED"
    return value if isinstance(value, str) and value in allowed else "UNKNOWN"


def token_count(value):
    return value if type(value) is int and 0 <= value <= 10**12 else None


def ok_comparisons(text):
    stripped = text.strip() if isinstance(text, str) else ""
    pairs = (('"', '"'), ("'", "'"), ("`", "`"), ("(", ")"), ("[", "]"))
    return {
        "ok_case_insensitive": stripped.casefold() == "ok",
        "ok_with_period": stripped in {"OK.", "ok.", "Ok.", "oK."},
        "ok_with_surrounding_pair": any(stripped == left + "OK" + right for left, right in pairs),
    }


def summarize_response(response, http_status=None):
    # SDK text chỉ nối các part không phải thought của candidate đầu tiên.
    text = response.text
    candidates = response.candidates or []
    first = candidates[0] if candidates else None
    content = first.content if first else None
    feedback = response.prompt_feedback
    usage = response.usage_metadata
    diagnostics = {
        "sdk_returned": True,
        "candidate_count": len(candidates),
        "finish_reason": allowed_reason(first.finish_reason if first else None, FINISH_REASONS),
        "text_is_none": text is None,
        "has_text": isinstance(text, str) and bool(text),
        "text_length": len(text) if isinstance(text, str) else 0,
        "ok_after_strip": isinstance(text, str) and text.strip() == "OK",
        **ok_comparisons(text),
        "has_thought_parts": any(part.thought is True for part in (content.parts or []))
        if content
        else False,
        "prompt_token_count": token_count(usage.prompt_token_count) if usage else None,
        "output_token_count": token_count(usage.candidates_token_count) if usage else None,
        "thinking_token_count": token_count(usage.thoughts_token_count) if usage else None,
        "block_reason": allowed_reason(feedback.block_reason if feedback else None, BLOCK_REASONS),
    }
    # Không nhận text bất kỳ, phần suy nghĩ, kết quả cắt cụt hoặc bị chặn là thành công.
    valid = (
        diagnostics["ok_after_strip"]
        and diagnostics["finish_reason"] in {"STOP", "NOT_PROVIDED"}
        and diagnostics["block_reason"] in {"NOT_PROVIDED", "BLOCKED_REASON_UNSPECIFIED"}
    )
    result = {
        "outcome": "success" if valid else "failed",
        "diagnostics": diagnostics,
        "http_status_source": "http_client" if http_status is not None else "unavailable",
    }
    if http_status is not None:
        result["http_status"] = http_status
    result["result" if valid else "code"] = "OK" if valid else "unexpected_output"
    return result


async def text_request(settings, key):
    from google import genai
    from google.genai import errors, types

    observed_status = None

    async def record_status(response):
        nonlocal observed_status
        # Chỉ lấy số status, không đọc body/headers hoặc giữ response.
        status = response.status_code
        observed_status = status if type(status) is int and 100 <= status <= 599 else None

    try:
        async with genai.Client(
            api_key=key,
            vertexai=False,
            enterprise=False,
            http_options=types.HttpOptions(
                api_version="v1",
                base_url="https://generativelanguage.googleapis.com",
                client_args={"trust_env": False},
                async_client_args={
                    "trust_env": False,
                    "event_hooks": {"response": [record_status]},
                },
                timeout=int(settings.ai_timeout_seconds * 1000),
                retry_options=types.HttpRetryOptions(attempts=1),
            ),
        ).aio as client:
            response = await client.models.generate_content(
                model=settings.ai_model,
                contents=PROMPT,
                config=types.GenerateContentConfig(
                    max_output_tokens=settings.ai_max_output_tokens,
                    response_mime_type="text/plain",
                    tools=[],
                    automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
                    automatic_continuation=False,
                ),
            )
            return summarize_response(response, observed_status)
    except errors.APIError as error:
        return failure("http_error", error, error.code)
    except httpx2.ReadTimeout as error:
        return failure("read_timeout", error)
    except (httpx2.TimeoutException, TimeoutError) as error:
        return failure("sdk_timeout", error)
    except httpx2.RequestError as error:
        return failure("transport_error", error)
    except Exception as error:
        return failure("sdk_error", error)


async def run_probe(settings, key):
    # Chừa 5 giây để phân biệt lỗi SDK với hạn ngoài của công cụ; không đổi settings/web.
    try:
        return await asyncio.wait_for(text_request(settings, key), settings.ai_timeout_seconds + 5)
    except TimeoutError as error:
        return failure("probe_deadline", error)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Kiểm tra Gemini bằng một request ngắn; gọi API thật và có thể phát sinh phí."
    )
    parser.add_argument("--settings", type=Path, required=True, help="File settings hiện có")
    parser.add_argument(
        "--allow-real-api",
        action="store_true",
        help="Chủ động đồng ý một lần gọi API có thể tính phí",
    )
    args = parser.parse_args(argv)
    if not args.allow_real_api:
        print(json.dumps({"outcome": "not_sent", "code": "confirmation_required"}))
        return 64
    print(
        "Lệnh này gọi API Gemini thật một lần và có thể phát sinh chi phí. "
        "Không gửi dữ liệu backup.",
        file=sys.stderr,
    )
    started = time.monotonic()
    key = None
    try:
        with quiet_sdk():
            settings = Settings(**json.loads(args.settings.read_text(encoding="utf-8")))
            if not settings.ai_model:
                result = {"outcome": "not_sent", "code": "model_missing"}
            else:
                key = read_key(settings)
                result = asyncio.run(run_probe(settings, key))
    except ProviderFailure as error:
        result = {
            "outcome": "not_sent",
            "code": error.code
            if error.code in {"key_missing", "key_unsafe", "key_invalid"}
            else "key_invalid",
        }
    except KeyboardInterrupt:
        result = {"outcome": "interrupted", "code": "cancelled"}
    except Exception as error:
        result = failure("probe_error", error)
    finally:
        key = None
    result["elapsed_ms"] = int((time.monotonic() - started) * 1000)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0 if result["outcome"] == "success" else 1


if __name__ == "__main__":
    raise SystemExit(main())
