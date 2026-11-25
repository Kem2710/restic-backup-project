"""Yêu cầu quản trị là job bền vững, không có bản cấu hình thứ hai."""

import json
import time
import uuid

from fastapi import HTTPException
from sqlalchemy import select

from ..models import ManagementJob
from . import jobs
from .config_lock import shared_config

OPERATIONS = (
    "policy_update",
    "schedule_install",
    "schedule_update",
    "schedule_enable",
    "schedule_disable",
    "check",
    "check_read_data",
    "retention_preview",
)


def allowed(settings, operation):
    if operation == "policy_update":
        return settings.allow_policy_changes
    if operation.startswith("schedule_"):
        return settings.allow_schedule_control
    if operation in {"check", "check_read_data", "retention_preview"}:
        return settings.allow_maintenance_jobs
    return False


def require_permission(settings, operation):
    if not allowed(settings, operation):
        raise HTTPException(
            403,
            {"code": "management_disabled", "message": "Server chưa cấp quyền cho thao tác này."},
        )


def duplicate(database, settings, requester, key, operation, parameters):
    jobs.require_schema(database)
    require_permission(settings, operation)
    jobs.validate_key(key)
    with database.sessions() as session:
        previous = session.scalar(
            select(ManagementJob).where(
                ManagementJob.requester == requester,
                ManagementJob.operation == operation,
                ManagementJob.idempotency_key == key,
            )
        )
        if previous:
            if previous.request_digest != jobs.digest_restore(parameters):
                raise HTTPException(
                    409,
                    {"code": "idempotency_conflict", "message": "Khóa đã dùng cho yêu cầu khác."},
                )
            return jobs.job_data(previous)
    return None


def enqueue(database, settings, requester, key, operation, parameters):
    jobs.require_schema(database)
    require_permission(settings, operation)
    jobs.validate_key(key)
    with shared_config(settings), database.sessions.begin() as session:
        jobs.serialize(session)
        previous = session.scalar(
            select(ManagementJob).where(
                ManagementJob.requester == requester,
                ManagementJob.operation == operation,
                ManagementJob.idempotency_key == key,
            )
        )
        if previous:
            if previous.request_digest != jobs.digest_restore(parameters):
                raise HTTPException(
                    409,
                    {"code": "idempotency_conflict", "message": "Khóa đã dùng cho yêu cầu khác."},
                )
            return jobs.job_data(previous)
        scope = jobs.configuration(settings)
        if scope["fingerprint"] != parameters["confirmation_fingerprint"]:
            raise HTTPException(
                409, {"code": "configuration_changed", "message": "Cấu hình đã đổi; xem trước lại."}
            )
        for model in jobs.MODELS:
            unresolved = session.scalar(
                select(model.id)
                .where(model.state == "interrupted", model.reviewed_at.is_(None))
                .limit(1)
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
            query = select(model.id).where(model.state.in_(jobs.ACTIVE))
            if operation in {"check", "check_read_data", "retention_preview"}:
                query = query.where(model.scope_key == scope["scope_key"])
            active = session.scalar(query.limit(1))
            if active:
                raise HTTPException(
                    409,
                    {
                        "code": "active_job",
                        "job_id": active,
                        "message": "Còn tác vụ chờ/chạy; chưa nhận thay đổi quản trị.",
                    },
                )
        if not jobs.worker_data(session, settings)["ready"]:
            raise HTTPException(
                503, {"code": "worker_unavailable", "message": "Worker chưa sẵn sàng."}
            )
        identifier = str(uuid.uuid4())
        job = ManagementJob(
            id=identifier,
            operation=operation,
            requester=requester,
            idempotency_key=key,
            created_at=int(time.time()),
            state="queued",
            correlation_id=identifier,
            request_json=json.dumps(parameters, ensure_ascii=False),
            request_digest=jobs.digest_restore(parameters),
            **{k: v for k, v in scope.items() if k not in {"sources", "raw_hash", "scope_hash"}},
        )
        session.add(job)
        session.flush()
        return jobs.job_data(job)


def arguments(job):
    data = json.loads(job.request_json)
    if job.operation == "policy_update":
        args = ["policy", "update"]
        for key in (
            "max_backup_age_hours",
            "keep_last",
            "keep_daily",
            "keep_weekly",
            "keep_monthly",
        ):
            args.extend(["--" + key.replace("_", "-"), str(data[key])])
        return args
    if job.operation.startswith("schedule_"):
        args = ["schedule", "web-" + data["action"]]
        if data["action"] in {"install", "update"}:
            args.extend(["--calendar", f"*-*-* {data['hour']:02}:{data['minute']:02}:00"])
        return args
    if job.operation in {"check", "check_read_data"}:
        return ["check", "--json", *(["--read-data"] if job.operation == "check_read_data" else [])]
    if job.operation == "retention_preview":
        return ["retention", "--dry-run", "--json"]
    raise ValueError("Thao tác không nằm trong allowlist.")
