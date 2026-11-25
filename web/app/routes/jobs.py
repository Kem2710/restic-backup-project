"""Đọc hàng đợi chung và enqueue backup; restore ở route riêng."""

from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select, union_all

from ..job_schemas import Capabilities, JobInfo, JobPage
from ..security import Identity
from ..services import jobs
from .auth import csrf_identity, require_admin

router = APIRouter(prefix="/api/jobs", dependencies=[Depends(require_admin)])


class BackupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    confirmation_fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")


@router.get("/capabilities", response_model=Capabilities)
def capabilities(request: Request):
    return jobs.capabilities(request.app.state.database, request.app.state.settings)


@router.post("/backup", status_code=202, response_model=JobInfo)
def backup(
    payload: BackupRequest,
    request: Request,
    identity: Annotated[Identity, Depends(require_admin)],
    _csrf: Annotated[Identity, Depends(csrf_identity)],
    idempotency_key: Annotated[str, Header(min_length=36, max_length=36)],
):
    if request.headers.get("content-type", "").split(";")[0] != "application/json":
        raise HTTPException(415, "Chỉ nhận JSON.")
    return jobs.enqueue(
        request.app.state.database,
        request.app.state.settings,
        identity.username,
        idempotency_key,
        payload.confirmation_fingerprint,
    )


@router.get("", response_model=JobPage)
def listing(
    request: Request, limit: int = Query(10, ge=1, le=100), offset: int = Query(0, ge=0, le=10000)
):
    if set(request.query_params) - {"limit", "offset"}:
        raise HTTPException(422, "Tham số không hợp lệ.")
    database = request.app.state.database
    jobs.require_schema(database)
    with database.sessions() as session:
        total = sum(
            session.scalar(select(func.count()).select_from(model)) for model in jobs.MODELS
        )
        ordered = union_all(
            *[select(model.id, model.created_at, model.operation) for model in jobs.MODELS]
        ).subquery()
        rows = session.execute(
            select(ordered)
            .order_by(ordered.c.created_at.desc(), ordered.c.id.desc())
            .limit(limit)
            .offset(offset)
        )
        items = [jobs.get_job(session, row.id) for row in rows]
        return {
            "items": [jobs.job_data(job) for job in items],
            "total": total,
            "limit": limit,
            "offset": offset,
            "worker": jobs.worker_data(session, request.app.state.settings),
        }


@router.get("/{job_id}", response_model=JobInfo)
def detail(job_id: str, request: Request):
    jobs.require_schema(request.app.state.database)
    with request.app.state.database.sessions() as session:
        job = jobs.get_job(session, job_id)
        if not job:
            raise HTTPException(404, "Không tìm thấy tác vụ.")
        return jobs.job_data(job)
