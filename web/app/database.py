"""Tệp nhạy cảm nằm ngoài mã nguồn; từ chối symlink/quyền quá rộng."""

import json
import os
import stat
from pathlib import Path

from sqlalchemy import URL, create_engine, event, inspect
from sqlalchemy.orm import sessionmaker

from .models import Admin, LoginLimit, LoginSession
from .settings import Settings


def prepare_runtime(settings: Settings) -> None:
    # This is a storage boundary check only, not a copy of backup configuration
    # or Restic business logic. Never open the password_file referenced by JSON.
    if settings.backup_config.is_file():
        config = json.loads(settings.backup_config.read_text(encoding="utf-8"))
        paths = [config.get("repository"), config.get("password_file"), *config.get("sources", [])]
        for value in paths:
            if not isinstance(value, str) or not value.startswith("/"):
                raise ValueError("Cấu hình backup cần đường dẫn tuyệt đối hợp lệ.")
            target = Path(value).resolve()
            if settings.runtime_dir.is_relative_to(target) or target.is_relative_to(
                settings.runtime_dir
            ):
                raise ValueError("Runtime web không được chồng lấn nguồn/kho/password backup.")
    directory = settings.runtime_dir
    if directory.is_symlink():
        raise ValueError("Runtime không được là symlink.")
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = directory.stat()
    if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) & 0o077:
        raise ValueError("Runtime phải thuộc tài khoản hiện tại và có quyền 700.")
    path = settings.database_path
    assert path is not None
    fd = os.open(path, os.O_CREAT | os.O_NOFOLLOW | os.O_RDWR, 0o600)
    try:
        info = os.fstat(fd)
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_uid != os.getuid()
            or info.st_nlink != 1
            or stat.S_IMODE(info.st_mode) & 0o077
        ):
            raise ValueError("Database phải là file thường quyền 600, không có liên kết cứng.")
    finally:
        os.close(fd)


class Database:
    def __init__(self, settings: Settings):
        prepare_runtime(settings)
        self.engine = create_engine(
            URL.create("sqlite", database=str(settings.database_path)),
            connect_args={"check_same_thread": False, "timeout": 5, "autocommit": False},
        )

        @event.listens_for(self.engine, "connect")
        def configure_sqlite(connection, _record):
            # Use rollback journal; SQLite creates it with the database mode.
            # Temporarily enable autocommit for this PRAGMA on Python >=3.12.
            original = connection.autocommit
            connection.autocommit = True
            connection.execute("PRAGMA foreign_keys=ON")
            connection.autocommit = original

        self.sessions = sessionmaker(self.engine, expire_on_commit=False)

    def initialize(self) -> None:
        from .migrations import migrate

        for table in (Admin.__table__, LoginSession.__table__, LoginLimit.__table__):
            table.create(self.engine, checkfirst=True)
        migrate(self)

    def require_initialized(self) -> None:
        if not {"admin", "login_sessions", "login_limit"}.issubset(
            inspect(self.engine).get_table_names()
        ):
            raise ValueError("Database chưa khởi tạo; chạy python -m app.manage init-db.")

    def close(self) -> None:
        self.engine.dispose()
