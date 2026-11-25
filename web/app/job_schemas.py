"""Hợp đồng JSON của hàng đợi, độc lập và không thay envelope API đọc cũ."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .management_schemas import ManagementOperation, ManagementResult

JobState = Literal["queued", "running", "succeeded", "incomplete", "failed", "interrupted"]


class StrictOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Summary(StrictOutput):
    snapshot_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    total_files_processed: int | None = None
    total_bytes_processed: int | None = None
    data_added: int | None = None
    total_files: int | None = None
    files_restored: int | None = None
    total_bytes: int | None = None
    bytes_restored: int | None = None
    files_skipped: int | None = None
    bytes_skipped: int | None = None


class Diagnostics(StrictOutput):
    signals: list[Literal["source_permission_denied", "source_entry_missing"]] | None = Field(
        default=None, max_length=2
    )
    stdout_bytes: int | None = None
    stderr_bytes: int | None = None
    output_truncated: bool | None = None
    raw_output_stored: bool | None = None
    summary_found: bool | None = None
    result_truncated: bool | None = None
    recovered_from_correlated_audit: bool | None = None


class JobInfo(StrictOutput):
    id: str
    operation: Literal["backup", "restore"] | ManagementOperation
    requester: str
    created_at: int
    started_at: int | None
    finished_at: int | None
    state: JobState
    config_file: str
    repository: str
    fingerprint: str
    cli_exit_code: int | None
    snapshot_id: str | None
    summary: Summary | ManagementResult | None
    diagnostics: Diagnostics | None
    error_code: str | None
    correlation_id: str
    worker_id: str | None
    heartbeat: int | None
    reviewed_at: int | None
    needs_review: bool
    parameters: dict | None = None
    before: dict | None = None
    after: dict | None = None
    restore_mode: Literal["all", "selected"] | None = None
    selected_path: str | None = None
    target_path: str | None = None
    restore_root: str | None = None


class WorkerInfo(StrictOutput):
    state: Literal["idle", "running", "blocked", "stopped", "offline", "stale"]
    heartbeat: int | None
    ready: bool


class JobPage(StrictOutput):
    items: list[JobInfo]
    total: int
    limit: int
    offset: int
    worker: WorkerInfo


class ConfirmationScope(StrictOutput):
    config_file: str
    repository: str
    sources: list[str]
    fingerprint: str


class Capabilities(StrictOutput):
    enabled: bool
    policy_enabled: bool = False
    schedule_enabled: bool = False
    maintenance_enabled: bool = False
    restore_enabled: bool = False
    restore_root: str | None = None
    scope: ConfirmationScope | None
    worker: WorkerInfo
    blocked: bool
