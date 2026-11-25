"""Log vòng đời AI bằng trường đóng; không ghi exception, payload hoặc secret thô."""

import json
import logging
import os
import re
from datetime import UTC, datetime

from .ai_error_details import CATEGORY_SOURCES, FIELDS, REASONS, REJECTION_CATEGORIES

LOGGER = logging.getLogger("backupctl.ai")
STAGES = {
    "server_started",
    "server_stopped",
    "reserved",
    "reused",
    "provider_started",
    "provider_returned",
    "output_validated",
    "provider_failed",
    "application_timeout",
    "cancelled",
    "unexpected_error",
    "finish_started",
    "finish_failed",
    "finish_committed",
    "finish_not_running",
}
EXCEPTIONS = {
    "APIError",
    "ClientError",
    "ServerError",
    "TimeoutError",
    "CancelledError",
    "ReadTimeout",
    "WriteTimeout",
    "ConnectTimeout",
    "PoolTimeout",
    "ConnectError",
    "ReadError",
    "WriteError",
    "RemoteProtocolError",
    "LocalProtocolError",
    "OperationalError",
    "IntegrityError",
    "DatabaseError",
    "ProgrammingError",
    "InvalidRequestError",
    "ValueError",
    "TypeError",
    "AttributeError",
    "RuntimeError",
    "ImportError",
    "ModuleNotFoundError",
    "ValidationError",
}
ERROR_CODES = {
    "key_rejected",
    "model_unavailable",
    "quota",
    "network",
    "timeout",
    "provider_unavailable",
    "provider_rejected",
    "invalid_response",
    "interrupted",
}


def exception_type(error):
    name = type(error).__name__
    return name if name in EXCEPTIONS else "UnexpectedException"


def emit(
    stage,
    *,
    identifier=None,
    job_id=None,
    elapsed_ms=None,
    error=None,
    sdk_status=None,
    error_code=None,
    reason=None,
    field_paths=None,
    category=None,
    category_source=None,
):
    if stage not in STAGES:
        return
    record = {
        "stage": stage,
        "time_utc": datetime.now(UTC).isoformat(timespec="milliseconds"),
        "pid": os.getpid(),
    }
    if isinstance(identifier, str) and re.fullmatch(r"[a-f0-9-]{36}", identifier):
        record["analysis_id"] = identifier
    if isinstance(job_id, str) and re.fullmatch(r"[a-f0-9-]{36}", job_id):
        record["job_id"] = job_id
    if type(elapsed_ms) is int and elapsed_ms >= 0:
        record["elapsed_ms"] = elapsed_ms
    if error in EXCEPTIONS | {"UnexpectedException"}:
        record["exception_type"] = error
    if type(sdk_status) is int and 100 <= sdk_status <= 599:
        record["sdk_status"] = sdk_status
    if error_code in ERROR_CODES:
        record["error_code"] = error_code
    if isinstance(reason, str) and reason in REASONS:
        record["provider_reason"] = reason
    if isinstance(field_paths, list):
        record["field_paths"] = [
            field if isinstance(field, str) and field in FIELDS else "UNKNOWN"
            for field in field_paths[:8]
        ]
    if isinstance(category, str) and category in REJECTION_CATEGORIES:
        record["rejection_category"] = category
    if isinstance(category_source, str) and category_source in CATEGORY_SOURCES:
        record["category_source"] = category_source
    # Không exc_info, str/repr(exception), đường dẫn, header, key hoặc nội dung model.
    LOGGER.warning("AI_DIAGNOSTIC %s", json.dumps(record, sort_keys=True))
