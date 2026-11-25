"""Triển khai hai user service; không khởi chạy dịch vụ hoặc sửa dữ liệu ứng dụng."""

import argparse
import fcntl
import hashlib
import json
import os
import pwd
import socket
import sqlite3
import stat
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

from .settings import PROJECT_ROOT, Settings

NAMES = ("backupctl-web.service", "backupctl-worker.service")
MANIFEST = ".backupctl-console.json"
FILES = (*NAMES, MANIFEST)
MARKER = "# backupctl-console-managed-v1\n"


class DeploymentError(ValueError):
    """Thông báo cố định, an toàn để hiển thị; không chứa đầu vào nhạy cảm."""


class FileSettings(Settings):
    @classmethod
    def settings_customise_sources(cls, settings_cls, init_settings, **_sources):
        return (init_settings,)


def safe_path(value):
    path = Path(value)
    if not path.is_absolute() or any(ord(c) < 32 or ord(c) == 127 for c in str(path)):
        raise DeploymentError("Cần đường dẫn tuyệt đối, không chứa ký tự điều khiển.")
    if any(p.is_symlink() for p in (path, *path.parents)):
        raise DeploymentError("Không dùng đường dẫn triển khai qua symlink.")
    return path


def private_file(path):
    safe_path(path)
    info = path.stat()
    if (
        not stat.S_ISREG(info.st_mode)
        or info.st_uid != os.getuid()
        or info.st_nlink != 1
        or info.st_mode & 0o077
    ):
        raise DeploymentError("Settings/database phải là file riêng của tài khoản, quyền 600/400.")


def read_settings(path):
    private_file(path)
    settings = FileSettings(**json.loads(path.read_text()))
    if settings.account_home != Path(pwd.getpwuid(os.getuid()).pw_dir):
        raise DeploymentError("account_home phải là thư mục nhà của tài khoản triển khai.")
    if not any(
        getattr(settings, name)
        for name in (
            "allow_backup_jobs",
            "allow_restore_jobs",
            "allow_policy_changes",
            "allow_schedule_control",
            "allow_maintenance_jobs",
        )
    ):
        raise DeploymentError("Worker cần ít nhất một quyền tác vụ đã được bật chủ động.")
    for executable in (settings.cli_path, settings.bash_path, settings.restic_path):
        if not executable.is_file() or not os.access(executable, os.R_OK):
            raise DeploymentError("Không đọc được CLI/Bash/Restic.")
    for executable in (settings.bash_path, settings.restic_path):
        if not os.access(executable, os.X_OK):
            raise DeploymentError("Bash/Restic cần quyền thực thi.")
    if not settings.backup_config.is_file() or not os.access(settings.backup_config, os.R_OK):
        raise DeploymentError("Không đọc được cấu hình backup hiện có.")
    if not os.access(settings.runtime_dir, os.R_OK | os.W_OK | os.X_OK):
        raise DeploymentError("Không truy cập được runtime hiện có.")
    info = settings.runtime_dir.stat()
    if info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise DeploymentError("Runtime cần thuộc tài khoản và có quyền 700.")
    return settings


def quote(value, *, command=False):
    value = str(value)
    if any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise DeploymentError("Unit không nhận ký tự điều khiển.")
    value = value.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%")
    if command:
        value = value.replace("$", "$$")
    return '"' + value + '"'


def render(path, settings, root=PROJECT_ROOT):
    # Giữ đường dẫn symlink Python trong venv, không resolve sang Python hệ thống.
    python = root / "web/.venv/bin/python"
    if not python.is_file() or not os.access(python, os.X_OK):
        raise DeploymentError("Không có Python thực thi trong web/.venv.")
    home = settings.account_home
    bus = Path(f"/run/user/{os.getuid()}")
    environment = {
        "HOME": str(home),
        "USER": pwd.getpwuid(os.getuid()).pw_name,
        "PATH": "/usr/local/bin:/usr/bin:/bin",
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
        "PYTHONPATH": str(root / "web"),
        "PYTHONUNBUFFERED": "1",
        "BACKUPWEB_SETTINGS": str(path),
        "XDG_CONFIG_HOME": str(home / ".config"),
        "XDG_STATE_HOME": str(home / ".local/state"),
        "XDG_CACHE_HOME": str(home / ".cache"),
        "XDG_RUNTIME_DIR": str(bus),
        "DBUS_SESSION_BUS_ADDRESS": f"unix:path={bus}/bus",
    }
    # env -i ngăn biến BACKUPWEB_* / SDK / proxy từ user manager trở thành
    # nguồn cấu hình thứ hai. Không đọc key/password, không nhúng secret.
    args = ["/usr/bin/env", "-i", *(f"{k}={v}" for k, v in environment.items())]
    result = {}
    for name, command in zip(NAMES, ("serve", "worker"), strict=True):
        # WorkingDirectory là một giá trị đường dẫn, không phải danh sách argv;
        # dấu nháy ở đây trở thành một phần của đường dẫn trên systemd.
        quote(root)  # Cùng kiểm tra ký tự điều khiển như các đối số.
        runtime = "WorkingDirectory=" + str(root).replace("%", "%%") + "\nExecStart="
        runtime += " ".join(
            quote(a, command=True) for a in [*args, python, "-m", "app.manage", command]
        )
        template = (PROJECT_ROOT / "systemd" / (name + ".in")).read_text()
        result[name] = template.replace("@RUNTIME@", runtime)
    return result


def runtime_status(settings):
    """Chỉ SELECT và thử flock trên file đã có; không tạo DB/lock/runtime."""
    private_file(settings.database_path)
    if not os.access(settings.database_path, os.W_OK):
        raise DeploymentError("Database hiện có cần quyền ghi của tài khoản để chạy web/worker.")
    with sqlite3.connect(settings.database_path.as_uri() + "?mode=ro", uri=True) as db:
        db.execute("PRAGMA query_only=ON")
        if db.execute("SELECT max(version) FROM schema_migrations").fetchone()[0] != 6:
            raise DeploymentError("Cần database schema 6 hiện có; công cụ không tự migration.")
        if db.execute("SELECT count(*) FROM admin").fetchone()[0] != 1:
            raise DeploymentError("Cần tài khoản quản trị hiện có; không tự tạo admin.")
        counts = {
            table: db.execute(
                f"SELECT count(*) FROM {table} WHERE state IN ('queued','running')"
            ).fetchone()[0]
            for table in ("backup_jobs", "restore_jobs", "management_jobs")
        }
        ai_running = db.execute(
            "SELECT count(*) FROM ai_analyses WHERE state='running' AND deadline_at>unixepoch()"
        ).fetchone()[0]
    held = False
    lock = settings.runtime_dir / "worker.lock"
    if lock.exists() or lock.is_symlink():
        private_file(lock)
        fd = os.open(lock, os.O_RDONLY | os.O_NOFOLLOW)
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                held = True
        finally:
            os.close(fd)
    with socket.socket() as sock:
        sock.settimeout(0.3)
        busy = sock.connect_ex(("127.0.0.1", urlsplit(settings.origin).port or 8000)) == 0
    return {
        "port_busy": busy,
        "worker_lease_held": held,
        "pending_jobs": counts,
        "ai_running_before_deadline": ai_running,
    }


class Manager:
    def run(self, *args):
        result = subprocess.run(
            ["systemctl", "--user", *args],
            capture_output=True,
            text=True,
            timeout=15,
        )
        if result.returncode:
            raise DeploymentError(
                "Không truy vấn/nạp lại được user manager; kiểm tra journal thủ công."
            )
        return result.stdout

    def inspect(self, directory):
        states = {}
        paths = subprocess.run(
            ["systemd-analyze", "--user", "unit-paths"],
            capture_output=True,
            text=True,
            timeout=15,
            check=True,
        ).stdout.splitlines()
        if str(directory) not in paths:
            raise DeploymentError("Không xác định được đường dẫn tìm unit.")
        for base in paths:
            for name in (*NAMES, "service", "backupctl-.service"):
                if list((Path(base) / (name + ".d")).glob("*.conf")):
                    raise DeploymentError(
                        "Có drop-in tác động tới service; cần đối chiếu thủ công."
                    )
        for name in NAMES:
            output = self.run(
                "show",
                name,
                "--no-pager",
                "-p",
                "LoadState,ActiveState,UnitFileState,FragmentPath,DropInPaths",
            )
            state = dict(line.split("=", 1) for line in output.splitlines() if "=" in line)
            if state.get("LoadState") not in {"loaded", "not-found"} or state.get("DropInPaths"):
                raise DeploymentError("Unit bị mask/lỗi hoặc có drop-in; cần xử lý thủ công.")
            fragment = state.get("FragmentPath")
            if fragment and fragment != str(directory / name):
                raise DeploymentError("Trùng tên với unit ngoài thư mục cài; không ghi đè.")
            states[name] = state
        return states


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def read_units(directory):
    safe_path(directory)
    if directory.exists():
        info = directory.stat()
        if info.st_uid != os.getuid() or info.st_mode & 0o022:
            raise DeploymentError("Thư mục unit phải thuộc tài khoản, không cho nhóm/khác ghi.")
    result = {}
    for name in FILES:
        path = safe_path(directory / name)
        if path.exists():
            if not path.is_file() or path.stat().st_uid != os.getuid():
                raise DeploymentError("Unit/manifest không phải file của tài khoản.")
            if path.stat().st_size > 65536:
                raise DeploymentError("Unit/manifest vượt giới hạn đọc an toàn.")
            result[name] = path.read_text()
        else:
            result[name] = None
    return result


def owned(files):
    try:
        hashes = json.loads(files[MANIFEST])["hashes"]
        return hashes == {name: digest(files[name]) for name in NAMES} and all(
            files[name].startswith(MARKER) for name in NAMES
        )
    except (ValueError, KeyError, TypeError, AttributeError):
        return False


def verify(units):
    with tempfile.TemporaryDirectory(prefix="backupctl-unit-verify-") as folder:
        paths = []
        for name, value in units.items():
            path = Path(folder) / name
            path.write_text(value)
            paths.append(str(path))
        # Chỉ kiểm tra cú pháp bộ unit này, không kéo dependency/cảnh báo từ
        # các service bên thứ ba trong default.target của tài khoản đang dùng.
        for name in ("basic.target", "shutdown.target", "default.target"):
            (Path(folder) / name).write_text("[Unit]\nDescription=Isolated verification target\n")
        result = subprocess.run(
            ["systemd-analyze", "--user", "--man=no", "verify", *paths],
            env={**os.environ, "SYSTEMD_UNIT_PATH": folder},
            capture_output=True,
            text=True,
            timeout=20,
        )
        if result.returncode or result.stderr.strip():
            raise DeploymentError("systemd-analyze verify chưa đạt; chưa cài unit.")


def write_units(directory, files):
    for name, value in files.items():
        target = directory / name
        if value is None:
            target.unlink(missing_ok=True)
        else:
            fd, temporary = tempfile.mkstemp(prefix=".console-", dir=directory)
            try:
                with os.fdopen(fd, "w") as stream:
                    stream.write(value)
                    stream.flush()
                    os.fsync(stream.fileno())
                os.replace(temporary, target)
            finally:
                Path(temporary).unlink(missing_ok=True)


@contextmanager
def deployment_lock(directory):
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(
        directory / ".backupctl-console.lock", os.O_CREAT | os.O_NOFOLLOW | os.O_RDWR, 0o600
    )
    try:
        info = os.fstat(fd)
        if info.st_uid != os.getuid() or info.st_mode & 0o077 or not stat.S_ISREG(info.st_mode):
            raise DeploymentError("Khóa triển khai không an toàn.")
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


def change(action, directory, units, backup, manager, replace=False):
    """Backup trước thay đổi; không enable/start/stop, không sửa dữ liệu ứng dụng."""
    read_units(directory)
    with deployment_lock(directory):
        before = read_units(directory)
        states = manager.inspect(directory)
        if any(
            s.get("ActiveState") != "inactive"
            or s.get("UnitFileState") not in {"", "disabled", "static"}
            for s in states.values()
        ):
            raise DeploymentError("Cần dừng và disable cả hai service trước thay đổi unit.")
        if action == "rollback":
            private_file(backup / "backup.json")
            record = json.loads((backup / "backup.json").read_text())
            after = record["before"]
            if (
                record["directory"] != str(directory)
                or set(after) != set(FILES)
                or record["after_hashes"]
                != {k: digest(v) if v is not None else None for k, v in before.items()}
            ):
                raise DeploymentError("Backup khác đích hoặc unit đã đổi; không hoàn nguyên đè.")
            if any(
                v is not None and (not isinstance(v, str) or len(v) > 65536) for v in after.values()
            ):
                raise DeploymentError("Backup unit không hợp lệ.")
        else:
            if action == "install":
                if any(v is not None for v in before.values()) and not replace:
                    raise DeploymentError(
                        "Đã có unit/manifest; dùng --replace cùng backup mới nếu muốn thay."
                    )
                verify(units)
                after = {
                    **units,
                    MANIFEST: json.dumps(
                        {"hashes": {k: digest(v) for k, v in units.items()}}, sort_keys=True
                    )
                    + "\n",
                }
            else:
                if not owned(before):
                    raise DeploymentError("Chỉ gỡ bộ unit còn khớp manifest do công cụ tạo.")
                after = dict.fromkeys(FILES)
            safe_path(backup)
            if backup == directory or backup.is_relative_to(directory):
                raise DeploymentError("Backup cần nằm ngoài thư mục unit và là đường dẫn mới.")
            backup.mkdir(mode=0o700, parents=True, exist_ok=False)
            record = {
                "directory": str(directory),
                "before": before,
                "after_hashes": {k: digest(v) if v is not None else None for k, v in after.items()},
            }
            fd = os.open(backup / "backup.json", os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            with os.fdopen(fd, "w") as stream:
                json.dump(record, stream, sort_keys=True)
                stream.flush()
                os.fsync(stream.fileno())
        try:
            write_units(directory, after)
            manager.run("daemon-reload")
        except (OSError, ValueError):
            write_units(directory, before)
            try:
                manager.run("daemon-reload")
            except ValueError:
                raise DeploymentError(
                    "Đã trả file cũ; user manager chưa xác minh nạp lại."
                ) from None
            raise DeploymentError(
                "Không hoàn tất; đã trả file và nạp lại trạng thái trước thao tác."
            ) from None


class Parser(argparse.ArgumentParser):
    def error(self, _message):
        self.exit(64, "Tham số không hợp lệ; xem --help.\n")


def main(argv=None):
    parser = Parser(description="Triển khai systemd user; không tự start/enable dịch vụ")
    parser.add_argument("action", choices=["preview", "install", "uninstall", "rollback"])
    parser.add_argument("--settings", required=True, help="File JSON tuyệt đối đang sử dụng")
    parser.add_argument("--output", help="Thư mục mới chứa unit xem trước; không cài")
    parser.add_argument("--replace", action="store_true", help="Cho phép thay unit với backup mới")
    parser.add_argument("--backup-dir", help="Thư mục backup mới; rollback dùng backup đã có")
    args = parser.parse_args(argv)
    try:
        if os.geteuid() == 0:
            raise DeploymentError("Chạy bằng tài khoản thường, không dùng sudo.")
        if (args.output and args.action != "preview") or (
            args.replace and args.action != "install"
        ):
            raise DeploymentError("--output chỉ cho preview; --replace chỉ cho install.")
        path = safe_path(args.settings)
        settings = read_settings(path)
        directory = settings.account_home / ".config/systemd/user"
        units = render(path, settings)
        status = runtime_status(settings)
        read_units(directory)
        manager = Manager()
        states = manager.inspect(directory)
        if args.action == "preview":
            verify(units)
            if args.output:
                output = safe_path(args.output)
                output.mkdir(mode=0o700, parents=True, exist_ok=False)
                write_units(output, units)
            print(
                json.dumps(
                    {
                        "message": "Đã kiểm tra; chưa cài/start/enable.",
                        "settings": str(path),
                        "unit_directory": str(directory),
                        "runtime": status,
                        "services": states,
                        "existing_files": [
                            k for k, v in read_units(directory).items() if v is not None
                        ],
                    },
                    ensure_ascii=False,
                )
            )
            return 0
        if any(
            (
                status["port_busy"],
                status["worker_lease_held"],
                any(status["pending_jobs"].values()),
                status["ai_running_before_deadline"],
            )
        ):
            raise DeploymentError(
                "Đợi job xong, dừng web/worker terminal đúng nguồn rồi kiểm tra lại."
            )
        if not args.backup_dir:
            raise DeploymentError("Thao tác thay đổi cần --backup-dir rõ ràng.")
        change(args.action, directory, units, safe_path(args.backup_dir), manager, args.replace)
        print("Đã cập nhật unit và daemon-reload; không start/enable hoặc sửa dữ liệu ứng dụng.")
        return 0
    except DeploymentError as error:
        print(str(error), file=sys.stderr)
        return 65
    except (ValueError, OSError, sqlite3.Error, subprocess.SubprocessError, KeyError, TypeError):
        # Không in Pydantic input, nội dung unit cũ, stdout/stderr systemctl hoặc settings.
        print(
            "Chưa hoàn tất. Kiểm tra đường dẫn/quyền/schema 6, cổng/khóa/job, "
            "unit collision/drop-in, trạng thái inactive/disabled và backup; xem tài liệu Đợt 7.",
            file=sys.stderr,
        )
        return 65


if __name__ == "__main__":
    raise SystemExit(main())
