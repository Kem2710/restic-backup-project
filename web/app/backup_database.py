"""Bản sao SQLite nhất quán qua Online Backup API, không copy file đang ghi."""

import os
import sqlite3
from pathlib import Path

from .settings import PROJECT_ROOT


def backup_database(settings, output):
    path = Path(output)
    resolved = path.resolve()
    if (
        not path.is_absolute()
        or path.is_symlink()
        or resolved.is_relative_to(PROJECT_ROOT)
        or any(
            (p / ".git/HEAD").is_file() or (p / ".git").is_file()
            for p in (resolved.parent, *resolved.parent.parents)
        )
    ):
        raise ValueError("Bản sao phải ở đường dẫn mới, ngoài mã nguồn/Git.")
    if not settings.database_path.is_file():
        raise ValueError("Database chưa tồn tại.")
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_RDWR, 0o600)
    os.close(fd)
    try:
        with sqlite3.connect(str(settings.database_path)) as source:
            with sqlite3.connect(str(path)) as destination:
                source.backup(destination)
                if destination.execute("PRAGMA integrity_check").fetchone() != ("ok",):
                    raise ValueError("Bản sao không qua kiểm tra toàn vẹn.")
    except BaseException:
        path.unlink(missing_ok=True)
        raise
