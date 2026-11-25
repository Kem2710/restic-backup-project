"""Cấu hình do server kiểm soát; không lấy đường dẫn thực thi từ HTTP request."""

import json
import os
import pwd
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]
ACCOUNT_HOME = Path(pwd.getpwuid(os.getuid()).pw_dir)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="BACKUPWEB_", extra="forbid", frozen=True)

    cli_path: Path = PROJECT_ROOT / "backupctl.sh"
    bash_path: Path = Path("/usr/bin/bash")
    restic_path: Path = Path("/usr/bin/restic")
    account_home: Path = ACCOUNT_HOME
    backup_config: Path = ACCOUNT_HOME / ".config/backupctl/config.json"
    backup_state: Path = ACCOUNT_HOME / ".local/state/backupctl"
    runtime_dir: Path = ACCOUNT_HOME / ".local/share/backupctl-web"
    database_path: Path | None = None
    origin: str = "http://127.0.0.1:8000"
    cookie_secure: bool = False
    session_hours: int = Field(default=8, ge=1, le=168)
    login_attempts: int = Field(default=8, ge=1, le=50)
    login_window_seconds: int = Field(default=300, ge=30, le=3600)
    cli_timeout_seconds: float = Field(default=30, ge=0.1, le=300)
    cli_output_limit_bytes: int = Field(default=4 * 1024 * 1024, ge=1024, le=16 * 1024 * 1024)
    cli_concurrency: int = Field(default=2, ge=1, le=4)
    allow_ai_analysis: bool = False
    ai_key_file: Path | None = None
    ai_model: str = Field(default="", pattern=r"^([a-z0-9][a-z0-9.-]{0,100})?$")
    ai_timeout_seconds: float = Field(default=45, ge=1, le=120)
    ai_input_limit_bytes: int = Field(default=16384, ge=4096, le=32768)
    ai_output_limit_bytes: int = Field(default=24576, ge=4096, le=65536)
    ai_max_output_tokens: int = Field(default=2048, ge=256, le=4096)
    ai_concurrency: int = Field(default=1, ge=1, le=2)
    ai_requests_per_hour: int = Field(default=6, ge=1, le=60)
    allow_backup_jobs: bool = False
    allow_restore_jobs: bool = False
    allow_policy_changes: bool = False
    allow_schedule_control: bool = False
    allow_maintenance_jobs: bool = False
    maintenance_timeout_seconds: float = Field(default=7200, ge=1, le=86400)
    management_timeout_seconds: float = Field(default=120, ge=1, le=600)
    maintenance_result_limit_bytes: int = Field(
        default=4 * 1024 * 1024, ge=1024, le=16 * 1024 * 1024
    )
    restore_timeout_seconds: float = Field(default=3600, ge=0.5, le=86400)
    snapshot_max_nodes: int = Field(default=20000, ge=100, le=100000)
    backup_timeout_seconds: float = Field(default=3600, ge=0.5, le=86400)
    worker_stale_seconds: int = Field(default=15, ge=5, le=120)
    audit_window: int = Field(default=1000, ge=1, le=10000)

    @field_validator(
        "cli_path",
        "bash_path",
        "restic_path",
        "account_home",
        "backup_config",
        "backup_state",
        "runtime_dir",
        "database_path",
    )
    @classmethod
    def absolute_path(cls, value: Path | None) -> Path | None:
        if value is None:
            return None
        if not value.is_absolute() or any(ord(c) < 32 or ord(c) == 127 for c in str(value)):
            raise ValueError("Cần đường dẫn tuyệt đối, không có ký tự điều khiển.")
        if value.is_symlink():
            raise ValueError("Đường dẫn trực tiếp không được là symlink.")
        return value.resolve()

    @field_validator("ai_key_file")
    @classmethod
    def absolute_key_path(cls, value):
        if value is not None and (not value.is_absolute() or any(ord(c) < 32 for c in str(value))):
            raise ValueError("File key cần đường dẫn tuyệt đối hợp lệ.")
        return value

    @field_validator("origin")
    @classmethod
    def local_origin(cls, value: str) -> str:
        parsed = urlsplit(value)
        if (
            parsed.scheme not in {"http", "https"}
            or parsed.hostname not in {"127.0.0.1", "localhost"}
            or parsed.username
            or parsed.password
            or parsed.path
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError("Đợt 1 chỉ chấp nhận origin HTTP(S) localhost, không có path.")
        _ = parsed.port  # Validate port syntax.
        return value

    @model_validator(mode="after")
    def safe_runtime(self) -> "Settings":
        database = self.database_path or self.runtime_dir / "auth.sqlite3"
        object.__setattr__(self, "database_path", database)
        if database.parent != self.runtime_dir:
            raise ValueError("Database phải nằm trực tiếp trong runtime_dir riêng.")
        if self.runtime_dir == self.account_home or self.runtime_dir == Path("/"):
            raise ValueError("Cần một thư mục runtime chuyên biệt.")
        if self.runtime_dir.is_relative_to(PROJECT_ROOT):
            raise ValueError("Runtime/database phải nằm ngoài cây mã nguồn.")
        for parent in [self.runtime_dir, *self.runtime_dir.parents]:
            if (parent / ".git/HEAD").exists() or (parent / ".git").is_file():
                raise ValueError("Runtime phải nằm ngoài cây Git.")
        if self.backup_state.name != "backupctl":
            raise ValueError("backup_state phải kết thúc bằng backupctl để ánh xạ XDG_STATE_HOME.")
        if self.cookie_secure != (urlsplit(self.origin).scheme == "https"):
            raise ValueError("cookie_secure phải false trên HTTP, true trên HTTPS.")
        if (
            self.runtime_dir.is_relative_to(self.backup_state)
            or self.backup_state.is_relative_to(self.runtime_dir)
            or self.runtime_dir in self.backup_config.parents
        ):
            raise ValueError("Không đặt runtime web vào state/config backup.")
        return self


def load_settings() -> Settings:
    """Tệp JSON tùy chọn chỉ định bằng env; không tự source .env hay đọc password."""
    filename = os.environ.get("BACKUPWEB_SETTINGS")
    if filename:
        path = Path(filename)
        if not path.is_absolute() or not path.is_file():
            raise ValueError("BACKUPWEB_SETTINGS phải là đường dẫn JSON tuyệt đối tồn tại.")
        return Settings(**json.loads(path.read_text(encoding="utf-8")))
    return Settings()
