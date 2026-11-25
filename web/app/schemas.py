"""Hợp đồng HTTP có kiểu; bỏ trường CLI ngoài nhu cầu thay vì trả raw output."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=1, max_length=64)
    password: SecretStr = Field(min_length=1, max_length=1024)


class SessionInfo(BaseModel):
    username: str
    expires_at: int
    csrf_token: str


class Scope(BaseModel):
    config_file: str
    repository: str
    hostname: str
    sources: list[str]


class Snapshot(BaseModel):
    id: str
    time: str
    hostname: str
    paths: list[str]

    @field_validator("time")
    @classmethod
    def valid_time(cls, value: str) -> str:
        from datetime import datetime

        parsed = datetime.fromisoformat(value)
        if parsed.tzinfo is None:
            raise ValueError("Snapshot cần timestamp có timezone.")
        return value


class AuditEvent(BaseModel):
    timestamp: str
    action: str
    phase: str
    result: str
    exit_code: int
    duration_seconds: int = 0
    scope: Scope | None = None
    snapshot_id: str | None = None
    # detail/raw stdout may contain paths or arbitrary text; never forward it.


class Freshness(BaseModel):
    state: Literal["fresh", "overdue", "never-backed-up", "unknown"]
    age_seconds: int | None
    max_backup_age_hours: int


class RepositoryInfo(BaseModel):
    state: str
    accessible: bool
    exit_code: int


class SourceInfo(BaseModel):
    path: str
    readable: bool


class WarningInfo(BaseModel):
    code: str
    message: str
    action: str


class UnitInfo(BaseModel):
    state: str
    load_state: str | None = None
    unit_file_state: str | None = None
    active_state: str | None = None
    sub_state: str | None = None
    result: str | None = None
    exit_code: int | None = None
    calendar: str | None = None
    next_trigger: str | None = None
    last_trigger: str | None = None
    last_start: str | None = None
    last_exit: str | None = None


class ScheduleInfo(BaseModel):
    manager: str
    query_exit_code: int
    timer: UnitInfo | None = None
    service: UnitInfo | None = None


class StatusInfo(BaseModel):
    schema_version: int
    queried_at_epoch: int
    query_exit_code: int
    scope: Scope
    sources: list[SourceInfo]
    repository: RepositoryInfo
    latest_snapshot: Snapshot | None
    latest_matching_snapshot: Snapshot | None
    last_backup: AuditEvent | None
    last_full_backup: AuditEvent | None
    freshness: Freshness
    systemd: ScheduleInfo
    warnings: list[WarningInfo]


class PageQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")
    limit: int = Field(default=50, ge=1, le=200)
    offset: int = Field(default=0, ge=0, le=10000)


class PageData(BaseModel):
    items: list[Snapshot] | list[AuditEvent]
    offset: int
    limit: int
    available: int
    has_more: bool
    scope: str


class CliMetadata(BaseModel):
    operation: str
    exit_code: int | None
    stderr_present: bool


class ApiError(BaseModel):
    code: str
    message: str


class ReadResponse(BaseModel):
    outcome: Literal["ok", "partial", "error"]
    cli: CliMetadata
    data: StatusInfo | ScheduleInfo | PageData | None
    error: ApiError | None = None
