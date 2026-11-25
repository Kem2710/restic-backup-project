"""Duyệt snapshot và enqueue restore, đích chỉ do server cấp."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field, model_validator
from starlette.concurrency import run_in_threadpool

from ..file_schemas import FilePage
from ..job_schemas import JobInfo
from ..security import Identity
from ..services import jobs, snapshot_files
from ..services.restore_policy import snapshot_path
from .auth import csrf_identity, require_admin

router = APIRouter(prefix="/api", dependencies=[Depends(require_admin)])


class RestoreRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    snapshot_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    confirmation_fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")
    restore_mode: Literal["all", "selected"]
    selected_path: str | None = Field(default=None, max_length=4096)

    @model_validator(mode="after")
    def valid_selection(self):
        if self.restore_mode == "all":
            if self.selected_path is not None:
                raise ValueError("Khôi phục toàn bộ không nhận đường dẫn.")
        elif not self.selected_path or snapshot_path(self.selected_path) == "/":
            raise ValueError("Chọn một đường dẫn chính xác trong snapshot.")
        return self


@router.get("/snapshots/{reference}/files", response_model=FilePage)
async def files(
    reference: str,
    request: Request,
    path: str = Query("/", max_length=4096),
    offset: int = Query(0, ge=0, le=100000),
    limit: int = Query(50, ge=1, le=200),
):
    if set(request.query_params) - {"path", "offset", "limit"}:
        raise HTTPException(422, "Tham số không hợp lệ.")
    try:
        snapshot_path(path)
    except ValueError:
        raise HTTPException(422, "Đường dẫn snapshot không hợp lệ.") from None
    settings = request.app.state.settings
    snapshot, nodes, scope = await snapshot_files.tree(
        settings, request.app.state.adapter, reference
    )
    return snapshot_files.directory_page(snapshot, nodes, scope, path, offset, limit, settings)


@router.post("/jobs/restore", status_code=202, response_model=JobInfo)
async def restore(
    payload: RestoreRequest,
    request: Request,
    identity: Annotated[Identity, Depends(require_admin)],
    _csrf: Annotated[Identity, Depends(csrf_identity)],
    idempotency_key: Annotated[str, Header(min_length=36, max_length=36)],
):
    async with request.app.state.restore_enqueue_lock:
        return await create_restore_request(payload, request, identity, idempotency_key)


async def create_restore_request(payload, request, identity, idempotency_key):
    if request.headers.get("content-type", "").split(";")[0] != "application/json":
        raise HTTPException(415, "Chỉ nhận JSON.")
    settings, database = request.app.state.settings, request.app.state.database
    data = payload.model_dump()
    previous = await run_in_threadpool(
        jobs.restore_duplicate, database, settings, identity.username, idempotency_key, data
    )
    if previous:
        return previous
    snapshot, nodes, scope = await snapshot_files.tree(
        settings, request.app.state.adapter, payload.snapshot_id
    )
    if scope["fingerprint"] != payload.confirmation_fingerprint:
        raise HTTPException(
            409, {"code": "configuration_changed", "message": "Cấu hình đã thay đổi; xác nhận lại."}
        )
    if payload.restore_mode == "selected":
        selected = nodes.get(payload.selected_path)
        if not selected or selected["type"] not in {"file", "dir"}:
            raise HTTPException(
                404,
                {
                    "code": "selection_not_found",
                    "message": "Mục chọn không phải file/thư mục trong snapshot.",
                },
            )
    return await run_in_threadpool(
        jobs.enqueue,
        database,
        settings,
        identity.username,
        idempotency_key,
        payload.confirmation_fingerprint,
        restore=data,
        snapshot=snapshot,
    )
