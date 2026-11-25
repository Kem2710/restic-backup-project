"""Xem trước và xác nhận yêu cầu quản trị, không thực thi ghi trong HTTP."""

import json
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from starlette.concurrency import run_in_threadpool

from ..job_schemas import JobInfo
from ..management_schemas import (
    CheckRequest,
    Confirmed,
    DailyPreview,
    PolicyRequest,
    ScheduleRequest,
)
from ..models import ManagementJob
from ..security import Identity
from ..services import jobs, management
from ..services.cli_adapter import Operation
from .auth import csrf_identity, require_admin

router = APIRouter(prefix="/api", dependencies=[Depends(require_admin)])
Admin = Annotated[Identity, Depends(require_admin)]
Csrf = Annotated[Identity, Depends(csrf_identity)]
Key = Annotated[str, Header(min_length=36, max_length=36, alias="Idempotency-Key")]


def configuration(request):
    try:
        return jobs.configuration(request.app.state.settings)
    except (OSError, ValueError, TypeError):
        raise HTTPException(
            503, {"code": "configuration_unavailable", "message": "Chưa đọc được cấu hình máy chủ."}
        ) from None


async def policy_data(request):
    settings = request.app.state.settings
    before = configuration(request)
    result = await request.app.state.adapter.run(Operation.POLICY)
    if result.error:
        raise HTTPException(
            502,
            {
                "code": result.error,
                "message": "Không đọc được chính sách; không dùng giá trị mặc định thay lỗi.",
                "cli_exit_code": result.exit_code,
            },
        )
    if before["fingerprint"] != configuration(request)["fingerprint"]:
        raise HTTPException(
            409, {"code": "configuration_changed", "message": "Cấu hình thay đổi khi đọc."}
        )
    return {
        **result.data.model_dump(),
        "fingerprint": before["fingerprint"],
        "editable": settings.allow_policy_changes,
        "maintenance_enabled": settings.allow_maintenance_jobs,
    }


@router.get("/policy")
async def policy(request: Request):
    return await policy_data(request)


@router.post("/policy/preview")
async def policy_preview(payload: PolicyRequest, request: Request, _csrf: Csrf):
    management.require_permission(request.app.state.settings, "policy_update")
    data = await policy_data(request)
    if data["fingerprint"] != payload.confirmation_fingerprint:
        raise HTTPException(
            409,
            {
                "code": "configuration_changed",
                "message": "Cấu hình đã đổi; tải lại trước khi xem trước.",
            },
        )
    after = payload.model_dump(exclude={"confirmation_fingerprint"})
    return {"before": data["policy"], "after": after, "fingerprint": data["fingerprint"]}


async def submit(request, identity, key, operation, parameters):
    previous = await run_in_threadpool(
        management.duplicate,
        request.app.state.database,
        request.app.state.settings,
        identity.username,
        key,
        operation,
        parameters,
    )
    if previous:
        return previous
    return await run_in_threadpool(
        management.enqueue,
        request.app.state.database,
        request.app.state.settings,
        identity.username,
        key,
        operation,
        parameters,
    )


@router.post("/policy", status_code=202, response_model=JobInfo)
async def update_policy(
    payload: PolicyRequest, request: Request, identity: Admin, _csrf: Csrf, key: Key
):
    return await submit(request, identity, key, "policy_update", payload.model_dump())


@router.get("/schedule/scope")
async def schedule_scope(request: Request):
    result = await request.app.state.adapter.run(Operation.SCHEDULE_SCOPE)
    if result.error:
        raise HTTPException(
            502, {"code": result.error, "message": "Chưa xác minh được phạm vi unit."}
        )
    return {
        **result.data.model_dump(),
        "enabled": request.app.state.settings.allow_schedule_control,
        "fingerprint": configuration(request)["fingerprint"],
    }


@router.post("/schedule/preview")
async def schedule_preview(payload: DailyPreview, request: Request, _csrf: Csrf):
    management.require_permission(request.app.state.settings, "schedule_install")
    if configuration(request)["fingerprint"] != payload.confirmation_fingerprint:
        raise HTTPException(409, {"code": "configuration_changed", "message": "Cấu hình đã đổi."})
    result = await request.app.state.adapter.schedule_preview(payload.hour, payload.minute)
    if result.error:
        raise HTTPException(
            422,
            {
                "code": result.error,
                "message": "Không xác minh được lịch hằng ngày; chưa thay đổi unit.",
            },
        )
    return result.data.model_dump()


@router.post("/schedule/actions", status_code=202, response_model=JobInfo)
async def schedule_action(
    payload: ScheduleRequest, request: Request, identity: Admin, _csrf: Csrf, key: Key
):
    operation = "schedule_" + payload.action
    parameters = payload.model_dump()
    previous = await run_in_threadpool(
        management.duplicate,
        request.app.state.database,
        request.app.state.settings,
        identity.username,
        key,
        operation,
        parameters,
    )
    if previous:
        return previous
    scope = await schedule_scope(request)
    expected = "absent" if payload.action == "install" else "matched"
    if scope["state"] != expected:
        raise HTTPException(
            409,
            {
                "code": "unit_scope_unverified",
                "message": "Unit chưa xác minh đúng phạm vi; không nhận điều khiển.",
            },
        )
    if scope["unit_fingerprint"] != payload.unit_fingerprint:
        raise HTTPException(
            409,
            {
                "code": "unit_scope_changed",
                "message": "Unit thay đổi sau preview; cần xác nhận lại.",
            },
        )
    return await submit(request, identity, key, operation, parameters)


@router.post("/jobs/check", status_code=202, response_model=JobInfo)
async def check(payload: CheckRequest, request: Request, identity: Admin, _csrf: Csrf, key: Key):
    return await submit(
        request,
        identity,
        key,
        "check_read_data" if payload.mode == "read_data" else "check",
        payload.model_dump(),
    )


@router.post("/jobs/retention-preview", status_code=202, response_model=JobInfo)
async def retention(payload: Confirmed, request: Request, identity: Admin, _csrf: Csrf, key: Key):
    return await submit(request, identity, key, "retention_preview", payload.model_dump())


@router.get("/jobs/{identifier}/retention-preview")
def retention_result(
    identifier: str,
    request: Request,
    offset: int = Query(0, ge=0, le=100000),
    limit: int = Query(50, ge=1, le=200),
):
    jobs.require_schema(request.app.state.database)
    with request.app.state.database.sessions() as session:
        job = session.get(ManagementJob, identifier)
        if not job or job.operation != "retention_preview":
            raise HTTPException(404, "Không có preview này.")
        if job.state != "succeeded" or not job.result_json:
            raise HTTPException(409, "Preview chưa hoàn tất hoặc không đủ dữ liệu.")
        items = json.loads(job.result_json)
        return {
            "items": items[offset : offset + limit],
            "total": len(items),
            "offset": offset,
            "limit": limit,
            "has_more": offset + limit < len(items),
            "created_at": job.created_at,
            "finished_at": job.finished_at,
            "fingerprint": job.fingerprint,
            "summary": json.loads(job.summary_json),
            "preview_only": True,
        }
