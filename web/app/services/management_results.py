"""Kết quả chẩn đoán cho phép; không nhận raw stdout/settings làm audit web."""

import json

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ..management_schemas import ManagementResult


class RetentionItem(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    group: int = Field(ge=0)
    hostname: str = Field(max_length=255)
    paths: list[str]
    id: str = Field(pattern=r"^[a-f0-9]{64}$")
    time: str
    decision: str = Field(pattern=r"^(keep|remove)$")


def safe_result(value):
    try:
        if not isinstance(value, dict):
            return None
        cleaned = {key: val for key, val in value.items() if key != "message_type"}
        return ManagementResult.model_validate(cleaned).model_dump(exclude_none=True)
    except (ValueError, TypeError, ValidationError):
        return None


def verified(job, result, code, settings):
    if (
        not result
        or result["operation"] != job.operation
        or result["request_digest"] != job.request_digest
        or result["cli_exit_code"] != code
        or result["completed"] != (code == 0)
    ):
        return False
    data = json.loads(job.request_json)
    if job.operation == "policy_update" and code == 0:
        return result.get("before") is not None and result.get("after") == {
            key: data[key]
            for key in (
                "max_backup_age_hours",
                "keep_last",
                "keep_daily",
                "keep_weekly",
                "keep_monthly",
            )
        }
    if job.operation.startswith("schedule_"):
        expected = str(settings.backup_state / f"unit-recovery-{job.id}")
        if (
            result.get("recovery_path") != expected
            or not result.get("before")
            or not result.get("after")
        ):
            return False
        if code == 0:
            after = result["after"]
            if job.operation in {"schedule_install", "schedule_update"}:
                return (
                    after["calendar"] == f"*-*-* {data['hour']:02}:{data['minute']:02}:00"
                    and not result["uncertain"]
                )
            enabled = job.operation == "schedule_enable"
            return (
                after["timer_enabled"] is enabled
                and after["timer_active"] is enabled
                and not result["uncertain"]
            )
    if job.operation in {"check", "check_read_data"}:
        return result.get("mode") == data["mode"]
    if job.operation == "retention_preview" and code == 0:
        return (
            result.get("preview_only") is True
            and result.get("group_by") == "host,paths"
            and result.get("result_sha256") is not None
        )
    return code != 0
