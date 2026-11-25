"""Cùng inode khóa với Bash; chỉ giữ lúc kiểm tra và commit enqueue."""

import fcntl
import hashlib
import os
import stat
from contextlib import contextmanager
from pathlib import Path

from fastapi import HTTPException


@contextmanager
def shared_config(settings):
    directory = Path(f"/tmp/backupctl-locks-{os.getuid()}")
    if directory.is_symlink():
        raise ValueError("Khóa cấu hình không an toàn.")
    directory.mkdir(mode=0o700, exist_ok=True)
    info = directory.stat()
    if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) & 0o077:
        raise ValueError("Thư mục khóa không an toàn.")
    key = hashlib.sha256(str(settings.backup_config).encode()).hexdigest()
    fd = os.open(directory / f"config-{key}.lock", os.O_CREAT | os.O_NOFOLLOW | os.O_RDWR, 0o600)
    try:
        info = os.fstat(fd)
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_uid != os.getuid()
            or info.st_nlink != 1
            or stat.S_IMODE(info.st_mode) & 0o077
        ):
            raise ValueError("File khóa không an toàn.")
        try:
            fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            raise HTTPException(
                409,
                {
                    "code": "configuration_busy",
                    "message": "CLI đang sửa cấu hình; chưa nhận yêu cầu.",
                },
            ) from None
        yield
    finally:
        os.close(fd)
