"""Hàng đợi bền vững; chỉ danh tính cấu hình, không lưu nội dung bí mật."""

import fcntl
import hashlib
import json
import os
import re
import stat
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import func, select, update

from .. import migrations
from ..models import BackupJob, ManagementJob, RestoreJob, WorkerState
from .config_lock import shared_config

MODELS = (BackupJob, ManagementJob, RestoreJob)
ACTIVE = ("queued", "running")
HEX = re.compile(r"^[a-f0-9]{64}$")


def configuration(settings):
    with settings.backup_config.open("rb") as stream:
        raw = stream.read(1024 * 1024 + 1)
    if len(raw) > 1024 * 1024:
        raise ValueError("Cấu hình quá lớn.")
    config = json.loads(raw)
    repository = config.get("repository")
    sources = config.get("sources")
    if not isinstance(repository, str) or not repository.startswith("/"):
        raise ValueError("Kho cần đường dẫn tuyệt đối.")
    if (
        not isinstance(sources, list)
        or not sources
        or not all(isinstance(p, str) and p.startswith("/") for p in sources)
    ):
        raise ValueError("Nguồn cần đường dẫn tuyệt đối.")
    repository = str(Path(repository).resolve())
    sources = sorted({str(Path(source).resolve()) for source in sources})
    config_file = str(settings.backup_config)
    raw_hash = hashlib.sha256(raw).hexdigest()
    identity = {"config_file": config_file, "repository": repository, "sources": sources}
    scope_hash = hashlib.sha256(
        (
            json.dumps(identity, sort_keys=True, ensure_ascii=False, separators=(",", ":")) + "\n"
        ).encode()
    ).hexdigest()
    resolved_paths = {
        key: str(Path(config[key]).resolve())
        for key in ("password_file", "exclude_file", "restore_dir", "expected_mountpoint")
        if isinstance(config.get(key), str)
    }
    fingerprint = hashlib.sha256(
        json.dumps([raw_hash, scope_hash, resolved_paths], sort_keys=True).encode()
    ).hexdigest()
    return {
        "config_file": config_file,
        "repository": repository,
        "sources": sources,
        "fingerprint": fingerprint,
        "raw_hash": raw_hash,
        "scope_hash": scope_hash,
        "scope_key": hashlib.sha256(json.dumps([config_file, repository]).encode()).hexdigest(),
    }


def lease_fd(settings):
    fd = os.open(
        settings.runtime_dir / "worker.lock", os.O_CREAT | os.O_NOFOLLOW | os.O_RDWR, 0o600
    )
    info = os.fstat(fd)
    if (
        not stat.S_ISREG(info.st_mode)
        or info.st_uid != os.getuid()
        or info.st_nlink != 1
        or stat.S_IMODE(info.st_mode) & 0o077
    ):
        os.close(fd)
        raise ValueError("Khóa worker không an toàn.")
    return fd


@contextmanager
def exclusive_worker(settings):
    fd = lease_fd(settings)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("Worker hoặc tiến trình tác vụ cũ vẫn giữ khóa.") from None
        yield fd
    finally:
        # Không LOCK_UN: con đang sống vẫn phải giữ cùng open file description.
        os.close(fd)


def lease_held(settings):
    fd = lease_fd(settings)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return False
        except BlockingIOError:
            return True
    finally:
        os.close(fd)


def serialize(session):
    # Lấy khóa ghi trước SELECT để mọi enqueue/claim cùng tuần tự, không nâng
    # cấp read transaction đã cũ. Không giữ transaction lúc chạy Bash.
    session.execute(
        update(WorkerState).where(WorkerState.id == 1).values(revision=WorkerState.revision + 1)
    )


def job_data(job):
    fields = (
        "id",
        "operation",
        "requester",
        "created_at",
        "started_at",
        "finished_at",
        "state",
        "config_file",
        "repository",
        "fingerprint",
        "cli_exit_code",
        "snapshot_id",
        "error_code",
        "correlation_id",
        "worker_id",
        "heartbeat",
        "reviewed_at",
    )
    result = {key: getattr(job, key) for key in fields}
    result["summary"] = json.loads(job.summary_json) if job.summary_json else None
    result["diagnostics"] = json.loads(job.diagnostics_json) if job.diagnostics_json else None
    if isinstance(job, ManagementJob):
        result["parameters"] = json.loads(job.request_json)
        result["before"] = json.loads(job.before_json) if job.before_json else None
        result["after"] = json.loads(job.after_json) if job.after_json else None
    if isinstance(job, RestoreJob):
        for key in ("restore_mode", "selected_path", "target_path", "restore_root"):
            result[key] = getattr(job, key)
    result["needs_review"] = job.state == "interrupted" and job.reviewed_at is None
    return result


def worker_data(session, settings):
    state = session.get(WorkerState, 1)
    held = lease_held(settings)
    fresh = bool(
        state
        and state.heartbeat
        and 0 <= time.time() - state.heartbeat < settings.worker_stale_seconds
    )
    phase = state.phase if state else "stopped"
    status = phase if held and fresh else "stale" if held else "offline"
    return {
        "state": status,
        "heartbeat": state.heartbeat if state else None,
        "ready": held and fresh and phase in {"idle", "running"},
    }


def require_schema(database):
    if not migrations.ready(database):
        raise HTTPException(
            503,
            {
                "code": "migration_required",
                "message": "Cần chạy migrate-db trước khi dùng hàng đợi.",
            },
        )


def capabilities(database, settings):
    require_schema(database)
    with database.sessions() as session:
        worker = worker_data(session, settings)
        blocked = any(
            session.scalar(
                select(func.count())
                .select_from(model)
                .where(model.state == "interrupted", model.reviewed_at.is_(None))
            )
            > 0
            for model in MODELS
        )
    scope = None
    if any(
        (
            settings.allow_backup_jobs,
            settings.allow_restore_jobs,
            settings.allow_policy_changes,
            settings.allow_schedule_control,
            settings.allow_maintenance_jobs,
        )
    ):
        try:
            scope = configuration(settings)
            for key in ("scope_key", "raw_hash", "scope_hash"):
                scope.pop(key)
        except (OSError, ValueError, TypeError):
            pass
    return {
        "enabled": settings.allow_backup_jobs,
        "restore_enabled": settings.allow_restore_jobs,
        "policy_enabled": settings.allow_policy_changes,
        "schedule_enabled": settings.allow_schedule_control,
        "maintenance_enabled": settings.allow_maintenance_jobs,
        "restore_root": restore_root(settings) if settings.allow_restore_jobs else None,
        "scope": scope,
        "worker": worker,
        "blocked": blocked,
    }


def restore_root(settings):
    try:
        value = json.loads(settings.backup_config.read_text()).get("restore_dir")
        return (
            str(Path(value).resolve()) if isinstance(value, str) and value.startswith("/") else None
        )
    except (OSError, ValueError, TypeError):
        return None


def digest_restore(payload):
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


def validate_key(key):
    try:
        if str(uuid.UUID(key)) != key:
            raise ValueError()
    except (ValueError, AttributeError):
        raise HTTPException(422, "Idempotency-Key phải là UUID chuẩn.") from None


def restore_duplicate(database, settings, requester, key, payload):
    require_schema(database)
    if not settings.allow_restore_jobs:
        raise HTTPException(
            403, {"code": "restore_disabled", "message": "Server chưa cho phép khôi phục."}
        )
    validate_key(key)
    with database.sessions() as session:
        previous = session.scalar(
            select(RestoreJob).where(
                RestoreJob.requester == requester, RestoreJob.idempotency_key == key
            )
        )
        if previous:
            if previous.request_digest != digest_restore(payload):
                raise HTTPException(
                    409,
                    {"code": "idempotency_conflict", "message": "Key đã dùng cho yêu cầu khác."},
                )
            return job_data(previous)
    return None


def get_job(session, identifier):
    return next((job for model in MODELS if (job := session.get(model, identifier))), None)


def enqueue(database, settings, requester, key, fingerprint, *, restore=None, snapshot=None):
    require_schema(database)
    operation = "restore" if restore is not None else "backup"
    model = RestoreJob if restore is not None else BackupJob
    allowed = settings.allow_restore_jobs if restore is not None else settings.allow_backup_jobs
    if not allowed:
        raise HTTPException(403, {"code": "read_only", "message": "Server đang ở chế độ chỉ xem."})
    validate_key(key)
    with shared_config(settings), database.sessions.begin() as session:
        serialize(session)
        previous = session.scalar(
            select(model).where(
                model.requester == requester,
                model.operation == operation,
                model.idempotency_key == key,
            )
        )
        if previous:
            if previous.fingerprint != fingerprint or (
                restore is not None and previous.request_digest != digest_restore(restore)
            ):
                raise HTTPException(
                    409,
                    {"code": "idempotency_conflict", "message": "Khóa đã dùng cho yêu cầu khác."},
                )
            return job_data(previous)
        unresolved = next(
            (
                identifier
                for item in MODELS
                if (
                    identifier := session.scalar(
                        select(item.id)
                        .where(item.state == "interrupted", item.reviewed_at.is_(None))
                        .limit(1)
                    )
                )
            ),
            None,
        )
        if unresolved:
            raise HTTPException(
                409,
                {
                    "code": "review_required",
                    "job_id": unresolved,
                    "message": "Cần đối chiếu tác vụ gián đoạn trước.",
                },
            )
        try:
            scope = configuration(settings)
        except (OSError, ValueError, TypeError):
            raise HTTPException(
                409,
                {"code": "configuration_unavailable", "message": "Chưa đọc được cấu hình server."},
            ) from None
        if scope["fingerprint"] != fingerprint:
            raise HTTPException(
                409,
                {
                    "code": "configuration_changed",
                    "message": "Cấu hình đã đổi. Mở lại hộp xác nhận.",
                },
            )
        active = next(
            (
                job
                for item in MODELS
                if (
                    job := session.scalar(
                        select(item).where(
                            item.scope_key == scope["scope_key"], item.state.in_(ACTIVE)
                        )
                    )
                )
            ),
            None,
        )
        if active:
            raise HTTPException(
                409,
                {
                    "code": "active_job",
                    "job_id": active.id,
                    "message": "Phạm vi này đã có tác vụ chờ hoặc đang chạy.",
                },
            )
        if not worker_data(session, settings)["ready"]:
            raise HTTPException(
                503,
                {
                    "code": "worker_unavailable",
                    "message": "Worker chưa sẵn sàng; kiểm tra terminal worker.",
                },
            )
        identifier = str(uuid.uuid4())
        extra = {}
        if restore is not None:
            from .restore_policy import restore_location

            try:
                root, target = restore_location(settings, snapshot.paths, identifier)
            except (OSError, ValueError, TypeError, KeyError):
                raise HTTPException(
                    409,
                    {
                        "code": "unsafe_restore_target",
                        "message": "Thư mục khôi phục không an toàn hoặc đã tồn tại.",
                    },
                ) from None
            extra = {
                "snapshot_id": snapshot.id,
                "restore_mode": restore["restore_mode"],
                "selected_path": restore["selected_path"],
                "target_path": target,
                "restore_root": root,
                "request_digest": digest_restore(restore),
            }
        job = model(
            id=identifier,
            requester=requester,
            idempotency_key=key,
            created_at=int(time.time()),
            state="queued",
            operation=operation,
            **extra,
            correlation_id=identifier,
            **{k: v for k, v in scope.items() if k not in {"sources", "raw_hash", "scope_hash"}},
        )
        session.add(job)
        session.flush()
        return job_data(job)
