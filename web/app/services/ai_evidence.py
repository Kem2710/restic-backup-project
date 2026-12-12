"""Dữ liệu egress theo allowlist; không redaction log bằng phỏng đoán/regex."""

import hashlib
import json

from fastapi import HTTPException

from ..ai_schemas import PROMPT_VERSION
from ..worker import audit_result
from . import jobs
from .ai_provider import request_spec
from .management import OPERATIONS

SIGNALS = {"source_permission_denied", "source_entry_missing"}
ERROR_CODES = {
    "configuration_changed",
    "configuration_unavailable",
    "configuration_invalid",
    "read_only",
    "repository_busy",
    "wrong_password",
    "repository_missing",
    "unreadable_files",
    "write_timeout",
    "worker_stopped",
    "worker_lost",
    "process_interrupted",
    "result_unverified",
    "storage_error",
    "unsafe_restore_target",
    "snapshot_or_selection_missing",
    "cli_failed",
    "configuration_busy",
    "unit_scope_changed",
    "preview_output_limit",
    "management_failed",
}
COUNTERS = {
    "total_files_processed",
    "total_bytes_processed",
    "data_added",
    "total_files",
    "files_restored",
    "total_bytes",
    "bytes_restored",
    "files_skipped",
    "bytes_skipped",
}
DIAG = {
    "stdout_bytes",
    "stderr_bytes",
    "output_truncated",
    "summary_found",
    "result_truncated",
    "recovered_from_correlated_audit",
    "raw_output_stored",
}


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def changed_components(saved_request, current_request, saved_prompt, current_prompt):
    # Tên thành phần đóng; không đưa giá trị bằng chứng hoặc prompt vào chẩn đoán.
    names = (
        "contents",
        "model",
        "system_instruction",
        "response_json_schema",
        "response_schema",
        "response_mime_type",
        "max_output_tokens",
        "tools",
        "automatic_function_calling",
        "automatic_continuation",
    )
    result = [name for name in names if saved_request.get(name) != current_request.get(name)]
    if saved_prompt != current_prompt:
        result.append("prompt_version")
    return result


def object_json(value):
    try:
        parsed = json.loads(value or "{}")
        return parsed if isinstance(parsed, dict) else {}
    except (ValueError, TypeError):
        return {}


def snapshot(database, settings, job_id, retry_of=""):
    jobs.require_schema(database)
    with database.sessions() as session:
        job = jobs.get_job(session, job_id)
        if not job:
            raise HTTPException(404, "Không có tác vụ này.")
        facts = []

        def add(source, code, value):
            facts.append(
                {"id": f"E{len(facts) + 1}", "source": source, "code": code, "value": value}
            )

        operation = (
            job.operation if job.operation in {"backup", "restore", *OPERATIONS} else "unknown"
        )
        state = (
            job.state
            if job.state in {*jobs.ACTIVE, "succeeded", "failed", "incomplete", "interrupted"}
            else "unknown"
        )
        add("job", "operation", operation)
        add("job", "state", state)
        for key in ("cli_exit_code", "created_at", "started_at", "finished_at"):
            value = getattr(job, key)
            if type(value) is int and 0 <= value <= 10**12:
                add("job", key, value)
        if job.error_code in ERROR_CODES:
            add("job", "reported_error_code", job.error_code)
        summary = object_json(job.summary_json)
        for key in sorted(COUNTERS):
            value = summary.get(key)
            if type(value) is int and 0 <= value <= 10**18:
                add("summary", key, value)
        mode = getattr(job, "restore_mode", None) or summary.get("mode")
        if mode in {"all", "selected", "metadata", "read_data"}:
            add("job", "mode", mode)
        diag = object_json(job.diagnostics_json)
        for key in sorted(DIAG):
            value = diag.get(key)
            if type(value) is bool or (type(value) is int and 0 <= value <= 10**12):
                add("diagnostics", key, value)
        valid_signals = []
        for signal in diag.get("signals", []) if isinstance(diag.get("signals"), list) else []:
            if isinstance(signal, str) and signal in SIGNALS and signal not in valid_signals:
                valid_signals.append(signal)
                add("structured_diagnostic", "signal", signal)
        # Chỉ trường kiểu đóng của end event khớp correlation/action/config/kho.
        try:
            event = audit_result(settings, job)
        except OSError:
            event = None
        audit_verified = bool(
            event
            and type(event.get("exit_code")) is int
            and event["exit_code"] == job.cli_exit_code
            and event.get("result") in {"success", "incomplete", "failed"}
        )
        if audit_verified:
            add("correlated_audit", "end_exit_code", event["exit_code"])
            add("correlated_audit", "end_result", event["result"])
        sufficient = bool(valid_signals) or (
            state == "succeeded" and audit_verified and bool(summary)
        )
        payload = {
            "schema_version": 1,
            "purpose": "review_success" if state == "succeeded" else "incident_review",
            "evidence": facts,
            "sufficient_evidence": sufficient,
            "missing": ["raw_output_not_available"]
            + ([] if audit_verified else ["verified_end_audit_missing"])
            + ([] if sufficient else ["diagnostic_context_insufficient"]),
        }
        request = request_spec(payload, settings)
        if len(canonical(request).encode()) > settings.ai_input_limit_bytes:
            raise HTTPException(
                422, {"code": "ai_input_limit", "message": "Bằng chứng vượt giới hạn gửi AI."}
            )
        fingerprint = hashlib.sha256(
            canonical(
                {
                    "request": request,
                    "prompt": PROMPT_VERSION,
                    "retry_of": retry_of,
                }
            ).encode()
        ).hexdigest()
        return {
            "job_id": job.id,
            "operation": operation,
            "state": state,
            "created_at": job.created_at,
            "eligible": state not in jobs.ACTIVE,
            "payload": payload,
            "request": request,
            "fingerprint": fingerprint,
            "sufficient_evidence": sufficient,
        }
