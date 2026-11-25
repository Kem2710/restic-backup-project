"""Allowlist chính sách/lịch/bảo trì; không có path, command hay flags tùy ý."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

ManagementOperation = Literal[
    "policy_update",
    "schedule_install",
    "schedule_update",
    "schedule_enable",
    "schedule_disable",
    "check",
    "check_read_data",
    "retention_preview",
]


class PolicyValues(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    max_backup_age_hours: int = Field(ge=1, le=1000000)
    keep_last: int = Field(ge=0, le=1000000)
    keep_daily: int = Field(ge=0, le=1000000)
    keep_weekly: int = Field(ge=0, le=1000000)
    keep_monthly: int = Field(ge=0, le=1000000)

    @model_validator(mode="after")
    def not_empty(self):
        if not self.keep_last + self.keep_daily + self.keep_weekly + self.keep_monthly:
            raise ValueError("Ít nhất một giá trị giữ snapshot phải lớn hơn 0.")
        return self


class Confirmed(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    confirmation_fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")


class PolicyRequest(PolicyValues, Confirmed):
    pass


class DailyPreview(Confirmed):
    hour: int = Field(ge=0, le=23)
    minute: int = Field(ge=0, le=59)


class ScheduleRequest(Confirmed):
    action: Literal["install", "update", "enable", "disable"]
    unit_fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")
    hour: int | None = Field(default=None, ge=0, le=23)
    minute: int | None = Field(default=None, ge=0, le=59)

    @model_validator(mode="after")
    def daily_only(self):
        if self.action in {"install", "update"}:
            if self.hour is None or self.minute is None:
                raise ValueError("Cần giờ/phút hằng ngày.")
        elif self.hour is not None or self.minute is not None:
            raise ValueError("Bật/tắt không nhận lịch mới.")
        return self


class CheckRequest(Confirmed):
    mode: Literal["metadata", "read_data"]


class ManagementResult(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    operation: ManagementOperation
    request_digest: str = Field(pattern=r"^[a-f0-9]{64}$")
    completed: bool
    cli_exit_code: int
    before: dict[str, int | str | bool | None] | None = None
    after: dict[str, int | str | bool | None] | None = None
    mode: Literal["metadata", "read_data"] | None = None
    preview_only: bool | None = None
    group_by: Literal["host,paths"] | None = None
    groups: int | None = Field(default=None, ge=0)
    keep: int | None = Field(default=None, ge=0)
    remove: int | None = Field(default=None, ge=0)
    result_sha256: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    policy: PolicyValues | None = None
    rollback: Literal["complete", "unverified"] | None = None
    uncertain: bool = False
    recovery_path: str | None = None

    @model_validator(mode="after")
    def safe_changes(self):
        for value in (self.before, self.after):
            if value is None:
                continue
            if self.operation == "policy_update":
                PolicyValues.model_validate(value)
            elif self.operation.startswith("schedule_"):
                if set(value) != {"calendar", "timer_enabled", "timer_active"}:
                    raise ValueError("Trường lịch ngoài allowlist.")
                if (
                    type(value["timer_enabled"]) is not bool
                    or type(value["timer_active"]) is not bool
                ):
                    raise ValueError("Trạng thái lịch không hợp lệ.")
                if value["calendar"] is not None and not isinstance(value["calendar"], str):
                    raise ValueError("Lịch không hợp lệ.")
            else:
                raise ValueError("Tác vụ này không thay chính sách/lịch.")
        return self


class PolicyView(BaseModel):
    config_file: str
    repository: str
    sources: list[str]
    policy: PolicyValues


class ExpectedUnit(BaseModel):
    cli: str
    config_file: str
    home: str
    state: str


class ScopeInfo(BaseModel):
    state: Literal["matched", "absent", "unverified", "unreachable"]
    reason: Literal[
        "verified",
        "not_installed",
        "user_bus_unavailable",
        "definition_mismatch",
        "effective_or_definition_mismatch",
        "override_detected",
    ]
    unit_fingerprint: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    calendar: str | None = None
    timezone: str | None = None
    expected: ExpectedUnit | None = None
    timer_enabled: bool | None = None
    timer_active: bool | None = None
    persistent: bool | None = None
    randomized_delay_seconds: int | None = None
    accuracy_seconds: int | None = None


class SchedulePreview(BaseModel):
    scope: ScopeInfo
    calendar: str
    next_expected: str
    timezone: str
    persistent: bool
    randomized_delay_seconds: int
    accuracy_seconds: int
