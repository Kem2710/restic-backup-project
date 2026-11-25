"""Ranh giới lưu trữ bổ sung của web; guard nghiệp vụ vẫn do Bash kiểm tra."""

import json
import os
import stat
from pathlib import Path, PurePosixPath

from ..settings import PROJECT_ROOT


def snapshot_path(value):
    if (
        not isinstance(value, str)
        or len(value) > 4096
        or not value.startswith("/")
        or any(ord(c) < 32 or ord(c) == 127 for c in value)
        or (value != "/" and (value.endswith("/") or "//" in value))
        or any(part in {".", ".."} for part in value.split("/"))
    ):
        raise ValueError("Đường dẫn snapshot không hợp lệ.")
    return value


def overlaps(first, second):
    return first == second or first.is_relative_to(second) or second.is_relative_to(first)


def restore_location(settings, original_sources, identifier):
    config = json.loads(settings.backup_config.read_text())
    raw = config.get("restore_dir")
    if not isinstance(raw, str) or not raw.startswith("/"):
        raise ValueError("Chưa có restore_dir tuyệt đối.")
    root = Path(raw)
    # Kiểm tra từng thành phần, kể cả liên kết đang trỏ tới đích hợp lệ.
    for component in (root, *root.parents):
        if component.is_symlink():
            raise ValueError("Thư mục khôi phục không được đi qua symlink.")
        if component.exists():
            info = component.stat()
            if stat.S_IMODE(info.st_mode) & 0o022 and not (info.st_mode & stat.S_ISVTX):
                raise ValueError("Thành phần cha không được cho nhóm/người khác ghi.")
    root = root.resolve()
    if root in {
        Path("/"),
        Path("/home"),
        Path("/tmp"),
        Path("/mnt"),
        Path("/media"),
        settings.account_home,
    }:
        raise ValueError("Cần thư mục khôi phục chuyên biệt.")
    protected = [
        PROJECT_ROOT,
        settings.runtime_dir,
        settings.backup_state,
        settings.backup_config,
        Path(config["repository"]).resolve(),
        Path(config["password_file"]).resolve(),
        *[Path(p).resolve() for p in config["sources"]],
        *[Path(p).resolve() for p in original_sources],
    ]
    if isinstance(config.get("exclude_file"), str):
        protected.append(Path(config["exclude_file"]).resolve())
    protected.extend(
        Path(p)
        for p in (
            "/bin",
            "/sbin",
            "/boot",
            "/dev",
            "/etc",
            "/lib",
            "/lib32",
            "/lib64",
            "/proc",
            "/root",
            "/run",
            "/sys",
            "/usr",
            "/var",
        )
    )
    if any(overlaps(root, path) for path in protected):
        raise ValueError("Đích khôi phục chồng lấn đường dẫn được bảo vệ.")
    nearest = root
    while not nearest.exists():
        nearest = nearest.parent
    info = nearest.stat()
    if (
        not stat.S_ISDIR(info.st_mode)
        or info.st_uid != os.getuid()
        or stat.S_IMODE(info.st_mode) & 0o022
        or not os.access(nearest, os.W_OK | os.X_OK)
    ):
        raise ValueError("Thư mục cha phải thuộc tài khoản và không cho nhóm/người khác ghi.")
    target = root / f"web-restore-{identifier}"
    if os.path.lexists(target):
        raise ValueError("Đích đã tồn tại; không ghi đè hoặc dùng lại.")
    return str(root), str(target)


def child_of(path, parent):
    return str(PurePosixPath(path).parent) == parent
