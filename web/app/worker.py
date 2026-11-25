"""Worker một máy, không tự chạy lại tác vụ đã bắt đầu."""

import hashlib
import json
import os
import selectors
import signal
import stat
import subprocess
import sys
import time
import uuid
from pathlib import Path

from sqlalchemy import select, update

from .migrations import ready
from .models import ManagementJob, WorkerState
from .process_guard import GUARD
from .services import management
from .services.cli_adapter import CliAdapter
from .services.jobs import HEX, MODELS, configuration, exclusive_worker, get_job, serialize
from .services.management_results import RetentionItem, safe_result, verified
from .services.restore_policy import restore_location

SUMMARY_KEYS = ("total_files_processed", "total_bytes_processed", "data_added")


def safe_summary(value):
    if not isinstance(value, dict) or not isinstance(value.get("snapshot_id"), str):
        return None
    if not HEX.fullmatch(value["snapshot_id"]):
        return None
    result = {"snapshot_id": value["snapshot_id"]}
    for key in SUMMARY_KEYS:
        number = value.get(key)
        if isinstance(number, int) and not isinstance(number, bool) and 0 <= number <= 2**63 - 1:
            result[key] = number
    return result


RESTORE_KEYS = (
    "total_files",
    "files_restored",
    "total_bytes",
    "bytes_restored",
    "files_skipped",
    "bytes_skipped",
)


def safe_restore_summary(value, snapshot_id):
    if not isinstance(value, dict) or not HEX.fullmatch(snapshot_id or ""):
        return None
    result = {"snapshot_id": snapshot_id}
    for key in RESTORE_KEYS:
        number = value.get(key)
        if number is None:
            number = 0  # Restic 0.18.1 bỏ bộ đếm bằng 0 (omitempty).
        if type(number) is not int or not 0 <= number <= 2**63 - 1:
            return None
        result[key] = number
    return result


def restore_verified(event, job, summary):
    if not event or not summary or event.get("exit_code") != 0 or event.get("result") != "success":
        return False
    try:
        detail = json.loads(event.get("detail", ""))
        return (
            detail.get("verified") is True
            and detail.get("target") == job.target_path
            and detail.get("selected_path") == job.selected_path
            and detail.get("snapshot_id") == job.snapshot_id
            and event.get("snapshot_id") == job.snapshot_id
            and safe_restore_summary(detail.get("summary"), job.snapshot_id) == summary
            and summary["files_restored"] >= summary["total_files"]
            and summary["total_bytes"] == summary["bytes_restored"]
            and summary["files_skipped"] == 0
            and summary["bytes_skipped"] == 0
        )
    except (ValueError, TypeError, AttributeError):
        return False


class OutputCollector:
    """Đọc hết pipe, chỉ giữ một dòng JSON hữu hạn và summary đã chọn khóa.

    Không lưu raw stdout/stderr dù có thể chứa password hoặc dữ liệu file.
    Dòng quá lớn bị bỏ; vẫn tiếp tục tìm summary ở các dòng sau.
    """

    def __init__(self, limit, operation="backup", snapshot_id=None, result_limit=4 * 1024 * 1024):
        self.result_limit = result_limit
        self.result_items = []
        self.result_bytes = 0
        self.result_hash = hashlib.sha256()
        self.result_truncated = False
        self.operation = operation
        self.snapshot_id = snapshot_id
        self.limit = limit
        self.counts = {"stdout": 0, "stderr": 0}
        self.line = bytearray()
        self.skip_line = False
        self.summary = None
        self.signals = set()
        self.err_line = bytearray()
        self.err_skip = False

    def feed(self, channel, chunk):
        self.counts[channel] += len(chunk)
        if channel != "stdout":
            for piece in chunk.splitlines(keepends=True):
                if not self.err_skip:
                    if len(self.err_line) + len(piece) > 65536:
                        self.err_line.clear()
                        self.err_skip = True
                    else:
                        self.err_line.extend(piece)
                if piece.endswith(b"\n"):
                    self.flush_stderr()
            return
        for piece in chunk.splitlines(keepends=True):
            if not self.skip_line:
                if len(self.line) + len(piece) > 65536:
                    self.line.clear()
                    self.skip_line = True
                    if self.operation == "retention_preview":
                        self.result_truncated = True
                else:
                    self.line.extend(piece)
            if piece.endswith(b"\n"):
                self.flush_line()

    def flush_line(self):
        if not self.skip_line:
            try:
                value = json.loads(self.line)
                if isinstance(value, dict) and value.get("message_type") == "error":
                    self.collect_signal(value)
                elif isinstance(value, dict) and value.get("message_type") == "management_result":
                    self.summary = safe_result(value)
                elif (
                    isinstance(value, dict)
                    and value.get("message_type") == "retention_item"
                    and self.operation == "retention_preview"
                ):
                    self.result_hash.update(bytes(self.line))
                    self.result_bytes += len(self.line)
                    try:
                        item = RetentionItem.model_validate(
                            {k: v for k, v in value.items() if k != "message_type"}
                        )
                        if self.result_bytes <= self.result_limit:
                            self.result_items.append(item.model_dump())
                        else:
                            self.result_truncated = True
                    except ValueError:
                        self.result_truncated = True
                elif isinstance(value, dict) and value.get("message_type") == "summary":
                    summary = (
                        safe_restore_summary(value, self.snapshot_id)
                        if self.operation == "restore"
                        else safe_summary(value)
                    )
                    if summary:
                        self.summary = summary
            except (ValueError, TypeError, UnicodeError, RecursionError):
                pass
        self.line.clear()
        self.skip_line = False

    def collect_signal(self, value):
        # Restic 0.18.1 ghi error JSON trên stderr, chỉ có error.message + item.
        # So khớp TOÀN BỘ thông báo với đúng item; không suy từ suffix của tên file.
        if (
            not isinstance(value, dict)
            or value.get("message_type") != "error"
            or value.get("during") not in {"archival", "scan"}
        ):
            return
        error = value.get("error")
        if not isinstance(error, dict):
            return
        signal = None
        if (
            error.get("Op") in {"open", "lstat", "read", "readdirent"}
            and type(error.get("Err")) is int
        ):
            signal = {13: "source_permission_denied", 2: "source_entry_missing"}.get(error["Err"])
        item = value.get("item")
        if isinstance(item, str) and len(item) <= 4096:
            for operation in ("open", "lstat", "read", "readdirent"):
                for reason, code in (
                    ("permission denied", "source_permission_denied"),
                    ("no such file or directory", "source_entry_missing"),
                ):
                    if error.get("message") == f"{operation} {item}: {reason}":
                        signal = code
        if signal:
            self.signals.add(signal)

    def flush_stderr(self):
        if not self.err_skip:
            try:
                self.collect_signal(json.loads(self.err_line))
            except (ValueError, TypeError, UnicodeError, RecursionError):
                pass
        self.err_line.clear()
        self.err_skip = False

    def diagnostics(self):
        return {
            **{f"{key}_bytes": value for key, value in self.counts.items()},
            "output_truncated": sum(self.counts.values()) > self.limit,
            "raw_output_stored": False,
            "summary_found": self.summary is not None,
            "result_truncated": self.result_truncated,
            **({"signals": sorted(self.signals)} if self.signals else {}),
        }


def audit_result(settings, job):
    """Chỉ nhận event end đúng correlation, config và kho, không dùng thời gian."""
    matches = []
    for suffix in (".3", ".2", ".1", ""):
        filename = settings.backup_state / f"events.jsonl{suffix}"
        try:
            with filename.open("rb") as stream:
                while line := stream.readline(65537):
                    if len(line) > 65536:
                        while line and not line.endswith(b"\n"):
                            line = stream.readline(65537)
                        continue
                    try:
                        event = json.loads(line)
                        scope = event.get("scope") or {}
                        if (
                            event.get("correlation_id") == job.correlation_id
                            and event.get("action") == job.operation
                            and event.get("phase") == "end"
                            and scope.get("config_file") == job.config_file
                            and scope.get("repository") == job.repository
                        ):
                            matches.append(event)
                    except (ValueError, AttributeError, TypeError, UnicodeError):
                        continue
        except FileNotFoundError:
            pass
    return matches[0] if len(matches) == 1 else None


def result_for(code):
    if code == 0:
        return "succeeded", None
    if code == 3:
        return "incomplete", "unreadable_files"
    if code in (11, 75):
        return "failed", "repository_busy"
    return "failed", {
        10: "repository_missing",
        12: "wrong_password",
        65: "configuration_invalid",
        66: "snapshot_or_selection_missing",
        73: "storage_error",
    }.get(code, "cli_failed")


class Worker:
    def __init__(self, database, settings):
        self.database = database
        self.settings = settings
        self.identifier = str(uuid.uuid4())
        self.stopping = False
        self.phase = "idle"
        self.last_heartbeat = 0
        self.active_id = None
        boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
        ticks = Path("/proc/self/stat").read_text().rsplit(")", 1)[1].split()[19]
        self.process_identity = f"{boot}:{os.getpid()}:{ticks}:{self.identifier}"

    def stop(self, _number=None, _frame=None):
        self.stopping = True

    def heartbeat(self, force=False):
        if not force and time.monotonic() - self.last_heartbeat < 1:
            return
        now = int(time.time())
        with self.database.sessions.begin() as session:
            serialize(session)
            state = session.get(WorkerState, 1)
            state.worker_id = self.identifier
            state.heartbeat = now
            state.phase = self.phase
            state.process_identity = self.process_identity
            if self.active_id:
                for model in MODELS:
                    session.execute(
                        update(model).where(model.id == self.active_id).values(heartbeat=now)
                    )
        self.last_heartbeat = time.monotonic()

    def recover(self):
        # Chỉ gọi SAU khi lấy lease độc quyền: không còn cây backup cũ giữ fd.
        with self.database.sessions.begin() as session:
            serialize(session)
            for model in MODELS:
                for job in session.scalars(select(model).where(model.state == "running")):
                    event = audit_result(self.settings, job)
                    summary = None
                    if event:
                        try:
                            detail = json.loads(event.get("detail", ""))
                            summary = (
                                safe_result(detail)
                                if isinstance(job, ManagementJob)
                                else safe_restore_summary(detail.get("summary"), job.snapshot_id)
                                if job.operation == "restore"
                                else safe_summary(detail)
                            )
                        except (ValueError, TypeError, AttributeError):
                            pass
                    code = event.get("exit_code") if event else None
                    if isinstance(job, ManagementJob):
                        if (
                            event
                            and type(code) is int
                            and verified(job, summary, code, self.settings)
                            and not summary.get("uncertain")
                            and job.operation != "retention_preview"
                        ):
                            job.state, job.error_code = (
                                ("succeeded", None)
                                if code == 0
                                else ("failed", "management_failed")
                            )
                            job.cli_exit_code = code
                            job.summary_json = json.dumps(summary)
                            job.before_json = (
                                json.dumps(summary.get("before")) if summary.get("before") else None
                            )
                            job.after_json = (
                                json.dumps(summary.get("after")) if summary.get("after") else None
                            )
                            job.diagnostics_json = json.dumps(
                                {"recovered_from_correlated_audit": True}
                            )
                        else:
                            job.state, job.error_code = "interrupted", "worker_lost"
                        job.finished_at = int(time.time())
                        continue
                    backup_verified = bool(
                        event
                        and job.operation == "backup"
                        and event.get("result") == ("success" if code == 0 else "incomplete")
                        and (
                            (summary and event.get("snapshot_id") == summary["snapshot_id"])
                            or (code == 3 and summary is None and event.get("snapshot_id") is None)
                        )
                    )
                    known = (
                        type(code) is int
                        and 0 <= code <= 255
                        and code not in (130, 137, 143)
                        and (
                            (code not in (0, 3) and event.get("result") == "failed")
                            or backup_verified
                            or (
                                job.operation == "restore"
                                and (
                                    (code == 3 and event.get("result") == "failed")
                                    or restore_verified(event, job, summary)
                                )
                            )
                        )
                    )
                    if known:
                        job.state, job.error_code = result_for(code)
                        if job.operation == "restore" and code != 0:
                            job.state = "failed"
                        job.cli_exit_code = code
                        if job.operation == "backup":
                            job.snapshot_id = summary["snapshot_id"] if summary else None
                        job.summary_json = json.dumps(summary) if summary else None
                        job.diagnostics_json = json.dumps({"recovered_from_correlated_audit": True})
                    else:
                        job.state, job.error_code = "interrupted", "worker_lost"
                    job.finished_at = int(time.time())

    def claim(self):
        with self.database.sessions.begin() as session:
            serialize(session)
            unresolved = any(
                session.scalar(
                    select(model.id)
                    .where(model.state == "interrupted", model.reviewed_at.is_(None))
                    .limit(1)
                )
                for model in MODELS
            )
            if unresolved:
                self.phase = "blocked"
                return None
            candidates = [
                session.scalar(
                    select(model)
                    .where(model.state == "queued")
                    .order_by(model.created_at, model.id)
                    .limit(1)
                )
                for model in MODELS
            ]
            job = min(
                (item for item in candidates if item),
                key=lambda item: (item.created_at, item.id),
                default=None,
            )
            if job:
                job.state = "running"
                job.started_at = int(time.time())
                job.worker_id = self.identifier
                job.heartbeat = int(time.time())
                self.phase = "running"
            else:
                self.phase = "idle"
            return job

    def finish(self, job, state, error, code=None, summary=None, diagnostics=None, items=None):
        with self.database.sessions.begin() as session:
            serialize(session)
            current = get_job(session, job.id)
            current.state, current.error_code = state, error
            current.cli_exit_code = code
            if job.operation == "backup":
                current.snapshot_id = summary["snapshot_id"] if summary else None
            current.summary_json = json.dumps(summary) if summary else None
            current.diagnostics_json = json.dumps(diagnostics or {})
            if isinstance(job, ManagementJob):
                current.before_json = (
                    json.dumps(summary.get("before")) if summary and summary.get("before") else None
                )
                current.after_json = (
                    json.dumps(summary.get("after")) if summary and summary.get("after") else None
                )
                current.result_json = (
                    json.dumps(items, ensure_ascii=False)
                    if items is not None and state == "succeeded"
                    else None
                )
            current.finished_at = int(time.time())

    def execute(self, job, lease):
        try:
            current = configuration(self.settings)
            if current["fingerprint"] != job.fingerprint or current["scope_key"] != job.scope_key:
                self.finish(job, "failed", "configuration_changed")
                return
        except (ValueError, OSError, TypeError):
            self.finish(job, "failed", "configuration_unavailable")
            return
        allowed = (
            management.allowed(self.settings, job.operation)
            if isinstance(job, ManagementJob)
            else self.settings.allow_restore_jobs
            if job.operation == "restore"
            else self.settings.allow_backup_jobs
        )
        if not allowed:
            self.finish(job, "failed", "read_only")
            return
        if job.operation == "restore":
            try:
                root, target = restore_location(self.settings, [], job.id)
                if root != job.restore_root or target != job.target_path:
                    raise ValueError("Đích thay đổi.")
            except (OSError, ValueError, TypeError, KeyError):
                self.finish(job, "failed", "unsafe_restore_target")
                return
        env = CliAdapter(self.settings).environment()
        owner_fd = os.pidfd_open(os.getpid())
        wrapper = self.settings.runtime_dir / "restic-worker"
        # Wrapper không chứa bí mật, chỉ tạo trong runtime riêng.
        wrapper_text = (
            f"#!{sys.executable}\nimport runpy,sys\nsys.argv.insert(1,'restic')\n"
            f"runpy.run_path({GUARD!r},run_name='__main__')\n"
        )
        wrapper_fd = os.open(wrapper, os.O_CREAT | os.O_NOFOLLOW | os.O_WRONLY, 0o700)
        try:
            info = os.fstat(wrapper_fd)
            if (
                not stat.S_ISREG(info.st_mode)
                or info.st_uid != os.getuid()
                or info.st_nlink != 1
                or stat.S_IMODE(info.st_mode) & 0o077
            ):
                raise ValueError("Wrapper không an toàn.")
            os.ftruncate(wrapper_fd, 0)
            os.write(wrapper_fd, wrapper_text.encode())
        finally:
            os.close(wrapper_fd)
        env.update(
            BACKUPCTL_RESTIC=str(wrapper),
            BACKUPCTL_REAL_RESTIC=str(self.settings.restic_path),
            BACKUPCTL_OWNER_PIDFD=str(owner_fd),
            BACKUPCTL_LEASE_FD=str(lease),
            BACKUPCTL_CORRELATION_ID=job.correlation_id,
            BACKUPCTL_EXPECTED_CONFIG_SHA256=current["raw_hash"],
            BACKUPCTL_EXPECTED_SCOPE_SHA256=current["scope_hash"],
        )
        command = [
            sys.executable,
            GUARD,
            "exec",
            "bash",
            str(self.settings.bash_path),
            "--noprofile",
            "--norc",
            str(self.settings.cli_path),
            "--config",
            str(self.settings.backup_config),
            job.operation,
            "--json",
        ]
        if isinstance(job, ManagementJob):
            command = command[:-2] + management.arguments(job)
            env.update(
                BACKUPCTL_JOB_OPERATION=job.operation, BACKUPCTL_REQUEST_DIGEST=job.request_digest
            )
            if job.operation.startswith("schedule_"):
                env["BACKUPCTL_EXPECTED_UNIT_FINGERPRINT"] = json.loads(job.request_json)[
                    "unit_fingerprint"
                ]
        if job.operation == "restore":
            command.extend(["--snapshot", job.snapshot_id, "--target", job.target_path])
            if job.selected_path is not None:
                command.extend(["--path", job.selected_path])
            env.update(
                BACKUPCTL_RESTORE_NEW_TARGET="1",
                BACKUPCTL_WEB_RUNTIME=str(self.settings.runtime_dir),
                BACKUPCTL_EXPECTED_RESTORE_ROOT=job.restore_root,
            )
        collector = OutputCollector(
            self.settings.cli_output_limit_bytes,
            job.operation,
            job.snapshot_id,
            self.settings.maintenance_result_limit_bytes,
        )
        process = None
        reason = None
        try:
            process = subprocess.Popen(
                command,
                env=env,
                cwd=self.settings.cli_path.parent,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                start_new_session=True,
                pass_fds=(owner_fd, lease),
                shell=False,
            )
            timeout = (
                self.settings.maintenance_timeout_seconds
                if job.operation in {"check", "check_read_data", "retention_preview"}
                else self.settings.management_timeout_seconds
                if isinstance(job, ManagementJob)
                else self.settings.restore_timeout_seconds
                if job.operation == "restore"
                else self.settings.backup_timeout_seconds
            )
            deadline = time.monotonic() + timeout
            kill_at = None
            with selectors.DefaultSelector() as selector:
                for stream, name in ((process.stdout, "stdout"), (process.stderr, "stderr")):
                    os.set_blocking(stream.fileno(), False)
                    selector.register(stream, selectors.EVENT_READ, name)
                while selector.get_map() or not os.waitid(
                    os.P_PID, process.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT
                ):
                    self.heartbeat()
                    now = time.monotonic()
                    if reason is None and (self.stopping or now >= deadline):
                        reason = "worker_stopped" if self.stopping else "write_timeout"
                        kill_at = now + 2
                        self.kill_group(process, signal.SIGTERM)
                    if kill_at is not None and now >= kill_at:
                        self.kill_group(process, signal.SIGKILL)
                        kill_at = None
                    for key, _ in selector.select(0.1):
                        chunk = os.read(key.fd, 16384)
                        if chunk:
                            collector.feed(key.data, chunk)
                        else:
                            selector.unregister(key.fileobj)
                code = process.wait()
            collector.flush_line()
            collector.flush_stderr()
            summary = collector.summary
            if reason:
                self.finish(job, "interrupted", reason, code, summary, collector.diagnostics())
                return
            event = audit_result(self.settings, job)
            if isinstance(job, ManagementJob):
                proof = bool(
                    event
                    and event.get("exit_code") == code
                    and verified(job, summary, code, self.settings)
                )
                if proof:
                    try:
                        audit_summary = safe_result(json.loads(event.get("detail", "")))
                    except (ValueError, TypeError):
                        audit_summary = None
                    proof = audit_summary == summary
                state, error = ("succeeded", None) if code == 0 and proof else result_for(code)
                if (
                    code < 0
                    or code in (130, 137, 143)
                    or (code == 0 and not proof)
                    or (summary and summary.get("uncertain"))
                    or (summary and summary.get("cli_exit_code") != code)
                ):
                    state, error = "interrupted", "result_unverified"
                if code != 0 and state == "succeeded":
                    state, error = "failed", "management_failed"
                if code == 3:
                    state, error = "failed", "management_failed"
                if code in (76, 77):
                    state, error = "failed", "unit_scope_changed"
                if job.operation == "policy_update" and code == 75:
                    error = "configuration_busy"
                items = None
                if job.operation == "retention_preview" and state == "succeeded":
                    items = collector.result_items
                    if (
                        collector.result_truncated
                        or collector.result_hash.hexdigest() != summary.get("result_sha256")
                        or len(items) != summary.get("keep", 0) + summary.get("remove", 0)
                    ):
                        state, error = "failed", "preview_output_limit"
                self.finish(job, state, error, code, summary, collector.diagnostics(), items)
                return
            if code < 0 or code in (130, 137, 143):
                state, error = "interrupted", "process_interrupted"
            elif job.operation == "restore":
                if code == 0:
                    state, error = (
                        ("succeeded", None)
                        if restore_verified(event, job, summary)
                        else ("interrupted", "result_unverified")
                    )
                else:
                    state, error = result_for(code)
                    state = "failed"
            elif code in (0, 3) and not (
                event
                and event.get("exit_code") == code
                and event.get("result") == ("success" if code == 0 else "incomplete")
                and (
                    (summary and event.get("snapshot_id") == summary["snapshot_id"])
                    or (code == 3 and summary is None and event.get("snapshot_id") is None)
                )
            ):
                state, error = "interrupted", "result_unverified"
            else:
                state, error = result_for(code)
            self.finish(job, state, error, code, summary, collector.diagnostics())
        except BaseException:
            if process:
                self.kill_group(process, signal.SIGKILL)
                process.wait()
            # Lỗi DB vẫn giữ lease đến khi con kết thúc; lần tiếp quản
            # đối chiếu audit, không tự chạy lại.
            raise
        finally:
            os.close(owner_fd)
            if process:
                process.stdout.close()
                process.stderr.close()

    @staticmethod
    def kill_group(process, number):
        # Chỉ gửi khi con chưa được reap: PID/PGID chưa thể bị tái sử dụng.
        if process.returncode is not None:
            return
        try:
            os.killpg(process.pid, number)
        except ProcessLookupError:
            pass

    def run(self):
        if not ready(self.database):
            raise ValueError("Cần chạy migrate-db trước khi khởi động worker.")
        if not any(
            (
                self.settings.allow_backup_jobs,
                self.settings.allow_restore_jobs,
                self.settings.allow_policy_changes,
                self.settings.allow_schedule_control,
                self.settings.allow_maintenance_jobs,
            )
        ):
            raise ValueError("Chưa bật quyền backup/restore; worker không chạy ghi.")
        with exclusive_worker(self.settings) as lease:
            signal.signal(signal.SIGTERM, self.stop)
            signal.signal(signal.SIGINT, self.stop)
            self.recover()
            self.heartbeat(True)
            print("Worker sẵn sàng; Ctrl+C dừng có kiểm soát.", flush=True)
            try:
                while not self.stopping:
                    job = self.claim()
                    self.heartbeat(True)
                    if job:
                        self.active_id = job.id
                        self.execute(job, lease)
                        self.active_id = None
                    else:
                        time.sleep(0.25)
            finally:
                self.phase = "stopped"
                self.heartbeat(True)


def review_job(database, settings, identifier):
    if not ready(database):
        raise ValueError("Cần chạy migrate-db trước khi đối chiếu job.")
    # Dừng worker trước: lấy khóa chứng minh cây cũ không còn giữ quyền ghi.
    with exclusive_worker(settings), database.sessions.begin() as session:
        serialize(session)
        job = get_job(session, identifier)
        if not job or job.state != "interrupted":
            raise ValueError("Chỉ đối chiếu tác vụ interrupted.")
        job.reviewed_at = int(time.time())
