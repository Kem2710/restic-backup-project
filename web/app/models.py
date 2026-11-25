"""Dữ liệu xác thực và hàng đợi; không lưu mật khẩu kho hoặc log thô."""

from sqlalchemy import CheckConstraint, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Admin(Base):
    __tablename__ = "admin"
    __table_args__ = (CheckConstraint("id = 1", name="one_admin"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    password_hash: Mapped[str] = mapped_column(String(512))


class LoginSession(Base):
    __tablename__ = "login_sessions"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    admin_id: Mapped[int | None] = mapped_column(ForeignKey("admin.id"), nullable=True)
    expires_at: Mapped[int] = mapped_column(Integer, index=True)


class LoginLimit(Base):
    __tablename__ = "login_limit"
    __table_args__ = (CheckConstraint("id = 1", name="one_limit"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    window_end: Mapped[int] = mapped_column(Integer)


class SchemaMigration(Base):
    __tablename__ = "schema_migrations"
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    applied_at: Mapped[int] = mapped_column(Integer)


class WorkerState(Base):
    __tablename__ = "worker_state"
    __table_args__ = (CheckConstraint("id = 1", name="one_worker"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    revision: Mapped[int] = mapped_column(Integer, default=0)
    worker_id: Mapped[str | None] = mapped_column(String(36))
    heartbeat: Mapped[int | None] = mapped_column(Integer)
    phase: Mapped[str] = mapped_column(String(24), default="stopped")
    process_identity: Mapped[str | None] = mapped_column(String(160))


class JobColumns:
    """Cột chung; các bảng giữ ràng buộc nghiệp vụ độc lập."""

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    operation: Mapped[str] = mapped_column(String(16), default="backup")
    requester: Mapped[str] = mapped_column(String(64))
    idempotency_key: Mapped[str] = mapped_column(String(36))
    created_at: Mapped[int] = mapped_column(Integer, index=True)
    started_at: Mapped[int | None] = mapped_column(Integer)
    finished_at: Mapped[int | None] = mapped_column(Integer)
    state: Mapped[str] = mapped_column(String(24), index=True)
    config_file: Mapped[str] = mapped_column(String(4096))
    repository: Mapped[str] = mapped_column(String(4096))
    scope_key: Mapped[str] = mapped_column(String(64))
    fingerprint: Mapped[str] = mapped_column(String(64))
    cli_exit_code: Mapped[int | None] = mapped_column(Integer)
    snapshot_id: Mapped[str | None] = mapped_column(String(64))
    summary_json: Mapped[str | None] = mapped_column(String(2048))
    diagnostics_json: Mapped[str | None] = mapped_column(String(2048))
    error_code: Mapped[str | None] = mapped_column(String(64))
    correlation_id: Mapped[str] = mapped_column(String(36), unique=True)
    worker_id: Mapped[str | None] = mapped_column(String(36))
    heartbeat: Mapped[int | None] = mapped_column(Integer)
    reviewed_at: Mapped[int | None] = mapped_column(Integer)


class BackupJob(JobColumns, Base):
    __tablename__ = "backup_jobs"
    __table_args__ = (
        CheckConstraint("operation = 'backup'", name="backup_only"),
        CheckConstraint(
            "state IN ('queued','running','succeeded','incomplete','failed','interrupted')",
            name="job_states",
        ),
    )


class RestoreJob(JobColumns, Base):
    __tablename__ = "restore_jobs"
    __table_args__ = (
        CheckConstraint("operation = 'restore'", name="restore_only"),
        CheckConstraint("restore_mode IN ('all','selected')", name="restore_modes"),
        CheckConstraint(
            "state IN ('queued','running','succeeded','incomplete','failed','interrupted')",
            name="restore_states",
        ),
    )
    snapshot_id: Mapped[str] = mapped_column(String(64))
    restore_mode: Mapped[str] = mapped_column(String(16))
    selected_path: Mapped[str | None] = mapped_column(String(4096))
    target_path: Mapped[str] = mapped_column(String(4096), unique=True)
    restore_root: Mapped[str] = mapped_column(String(4096))
    request_digest: Mapped[str] = mapped_column(String(64))


class ManagementJob(JobColumns, Base):
    __tablename__ = "management_jobs"
    __table_args__ = (
        CheckConstraint(
            "operation IN ('policy_update','schedule_install','schedule_update',"
            "'schedule_enable','schedule_disable','check','check_read_data','retention_preview')",
            name="management_operations",
        ),
        CheckConstraint(
            "state IN ('queued','running','succeeded','incomplete','failed','interrupted')",
            name="management_states",
        ),
    )
    operation: Mapped[str] = mapped_column(String(32))
    request_json: Mapped[str] = mapped_column(String(4096))
    request_digest: Mapped[str] = mapped_column(String(64))
    before_json: Mapped[str | None] = mapped_column(String(4096))
    after_json: Mapped[str | None] = mapped_column(String(4096))
    result_json: Mapped[str | None] = mapped_column(Text)


class AIState(Base):
    """Khóa giao dịch AI riêng; không chiếm worker/config/repository."""

    __tablename__ = "ai_state"
    __table_args__ = (CheckConstraint("id = 1", name="one_ai_state"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    revision: Mapped[int] = mapped_column(Integer, default=0)


class AIAnalysis(Base):
    __tablename__ = "ai_analyses"
    __table_args__ = (
        CheckConstraint(
            "state IN ('running','succeeded','failed','interrupted')", name="ai_states"
        ),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    job_id: Mapped[str] = mapped_column(String(36), index=True)
    requester: Mapped[str] = mapped_column(String(64))
    idempotency_key: Mapped[str] = mapped_column(String(36))
    fingerprint: Mapped[str] = mapped_column(String(64))
    provider: Mapped[str] = mapped_column(String(32))
    model: Mapped[str] = mapped_column(String(128))
    prompt_version: Mapped[str] = mapped_column(String(32))
    retry_of: Mapped[str] = mapped_column(String(36), default="")
    created_at: Mapped[int] = mapped_column(Integer)
    deadline_at: Mapped[int] = mapped_column(Integer)
    finished_at: Mapped[int | None] = mapped_column(Integer)
    state: Mapped[str] = mapped_column(String(24))
    evidence_json: Mapped[str] = mapped_column(Text)
    request_json: Mapped[str] = mapped_column(Text)
    result_json: Mapped[str | None] = mapped_column(Text)
    error_code: Mapped[str | None] = mapped_column(String(48))
