"""Một request tổng hợp đúng cấu hình dashboard; không DB và không request tự lặp."""

import argparse
import asyncio
import hashlib
import json
import sys
import time
from pathlib import Path

from .gemini_probe import failure, quiet_sdk
from .services.ai_error_details import CATEGORY_SOURCES, FIELDS, REASONS, REJECTION_CATEGORIES
from .services.ai_evidence import canonical
from .services.ai_provider import (
    GeminiProvider,
    ProviderFailure,
    read_key,
    request_spec,
    validate_output,
)
from .settings import Settings


def synthetic_payload():
    return {
        "schema_version": 1,
        "purpose": "review_success",
        "evidence": [
            {"id": "E1", "source": "job", "code": "operation", "value": "retention_preview"},
            {"id": "E2", "source": "job", "code": "state", "value": "succeeded"},
            {"id": "E3", "source": "job", "code": "cli_exit_code", "value": 0},
            {"id": "E4", "source": "diagnostics", "code": "raw_output_stored", "value": False},
        ],
        "sufficient_evidence": False,
        "missing": ["raw_output_not_available", "diagnostic_context_insufficient"],
    }


async def run(settings, key):
    payload = synthetic_payload()
    spec = request_spec(payload, settings)
    fingerprint = hashlib.sha256(canonical(spec).encode()).hexdigest()
    if len(canonical(spec).encode()) > settings.ai_input_limit_bytes:
        return {
            "outcome": "not_sent",
            "code": "ai_input_limit",
            "probe_mode": "dashboard_synthetic",
            "request_fingerprint": fingerprint,
        }
    try:
        raw = await asyncio.wait_for(
            GeminiProvider().generate(settings, key, payload), settings.ai_timeout_seconds
        )
        validate_output(raw, payload, settings, key)
        result = {"outcome": "success", "result": "validated_synthetic_analysis"}
    except ProviderFailure as error:
        result = failure(error.code, error)
        if error.exception_type:
            result["exception_type"] = error.exception_type
        if type(error.sdk_status) is int and 100 <= error.sdk_status <= 599:
            result["http_status"] = error.sdk_status
        if error.reason in REASONS:
            result["provider_reason"] = error.reason
        result["field_paths"] = [field for field in error.field_paths[:8] if field in FIELDS]
        if error.category in REJECTION_CATEGORIES:
            result["rejection_category"] = error.category
        if error.category_source in CATEGORY_SOURCES:
            result["category_source"] = error.category_source
    except TimeoutError as error:
        result = failure("application_timeout", error)
    result["probe_mode"] = "dashboard_synthetic"
    result["request_fingerprint"] = fingerprint
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Một request Gemini có structured output như dashboard; có thể phát sinh phí."
    )
    parser.add_argument("--settings", type=Path, required=True)
    parser.add_argument("--allow-real-api", action="store_true")
    args = parser.parse_args(argv)
    if not args.allow_real_api:
        print(json.dumps({"outcome": "not_sent", "code": "confirmation_required"}))
        return 64
    print(
        "Gọi Gemini thật đúng một lần, có thể tính phí; chỉ gửi dữ liệu tổng hợp.", file=sys.stderr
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
                result = asyncio.run(run(settings, key))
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
