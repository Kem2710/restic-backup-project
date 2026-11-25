"""Bảo vệ tiến trình Linux bằng pidfd, PDEATHSIG và khóa được kế thừa.

Chỉ worker gọi module này. Không dùng PID đọc từ database để gửi tín hiệu.
"""

import ctypes
import os
import selectors
import signal
import subprocess
import sys
from pathlib import Path

GUARD = str(Path(__file__).resolve())


def parent_death_guard():
    parent = os.getppid()
    parent_fd = os.pidfd_open(parent)
    try:
        if ctypes.CDLL(None, use_errno=True).prctl(1, signal.SIGKILL, 0, 0, 0) != 0:
            raise OSError("Không thiết lập được PDEATHSIG.")
        with selectors.DefaultSelector() as selector:
            selector.register(parent_fd, selectors.EVENT_READ)
            if selector.select(0):
                raise OSError("Tiến trình cha đã dừng.")
    finally:
        os.close(parent_fd)


def execute():
    parent_death_guard()
    if sys.argv[2] == "bash":
        with selectors.DefaultSelector() as selector:
            selector.register(int(os.environ["BACKUPCTL_OWNER_PIDFD"]), selectors.EVENT_READ)
            if selector.select(0):
                raise SystemExit(70)
        os.environ["BACKUPCTL_CLI_PGID"] = str(os.getpid())
    os.execve(sys.argv[3], sys.argv[3:], os.environ)


def restic():
    """Wrapper là con của Bash; Restic con chết nếu wrapper bị SIGKILL."""
    owner_fd = int(os.environ["BACKUPCTL_OWNER_PIDFD"])
    lease = int(os.environ["BACKUPCTL_LEASE_FD"])
    group = int(os.environ["BACKUPCTL_CLI_PGID"])
    parent_fd = os.pidfd_open(os.getppid())
    command = [
        sys.executable,
        GUARD,
        "exec",
        "restic",
        os.environ["BACKUPCTL_REAL_RESTIC"],
        *sys.argv[2:],
    ]
    process = subprocess.Popen(
        command, pass_fds=(owner_fd, lease, int(os.environ["BACKUPCTL_CONFIG_FD"])), shell=False
    )
    try:
        with selectors.DefaultSelector() as selector:
            selector.register(owner_fd, selectors.EVENT_READ)
            selector.register(parent_fd, selectors.EVENT_READ)
            while process.poll() is None:
                if selector.select(0.1):
                    # Nhóm được tạo riêng bởi chính worker; wrapper cũng ở trong
                    # nhóm đó. Không nhắm tiến trình ngoài cây sở hữu này.
                    os.killpg(group, signal.SIGKILL)
            return process.returncode if process.returncode >= 0 else 128 - process.returncode
    finally:
        os.close(parent_fd)


if __name__ == "__main__":
    if sys.argv[1] == "exec":
        execute()
    elif sys.argv[1] == "restic":
        raise SystemExit(restic())
    else:
        raise SystemExit(64)
