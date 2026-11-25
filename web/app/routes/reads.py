from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from starlette.responses import JSONResponse

from ..schemas import ApiError, CliMetadata, PageData, PageQuery, ReadResponse
from ..services.cli_adapter import Operation
from .auth import require_admin

router = APIRouter(prefix="/api", dependencies=[Depends(require_admin)], tags=["read-only"])

ERRORS = {
    "timeout": (504, "CLI vượt thời hạn; nhóm tiến trình do adapter tạo đã bị dừng."),
    "busy": (503, "Đang có quá nhiều truy vấn; thử lại sau."),
    "executable_missing": (503, "CLI hoặc Bash chưa sẵn sàng; kiểm tra cấu hình server."),
    "spawn_failed": (503, "Không khởi chạy được CLI; kiểm tra cấu hình server."),
    "output_limit": (502, "CLI vượt giới hạn đầu ra; không trả dữ liệu bị cắt."),
    "invalid_output": (502, "Đầu ra CLI không đúng hợp đồng JSON."),
    "cli_failed": (502, "Truy vấn CLI thất bại; xem mã CLI, không suy ra danh sách rỗng."),
}


async def read_response(request: Request, operation: Operation, page: PageQuery | None = None):
    result = await request.app.state.adapter.run(operation)
    meta = CliMetadata(
        operation=operation.value, exit_code=result.exit_code, stderr_present=bool(result.stderr)
    )
    if result.error:
        status, message = ERRORS[result.error]
        body = ReadResponse(
            outcome="error",
            cli=meta,
            data=None,
            error=ApiError(code=result.error, message=message),
        )
    else:
        status = 207 if result.exit_code == 70 else 200
        data = result.data
        if page:
            if operation is Operation.AUDIT:
                data = list(reversed(data))  # Current log, most recent line first.
                scope = f"current-log-last-{request.app.state.settings.audit_window}-lines"
            else:
                # Restic RFC3339 includes offsets; parse instants for ordering.
                from datetime import datetime

                data = sorted(data, key=lambda row: datetime.fromisoformat(row.time), reverse=True)
                scope = "all-snapshots-within-output-limit"
            available = len(data)
            data = PageData(
                items=[row.model_dump() for row in data[page.offset : page.offset + page.limit]],
                offset=page.offset,
                limit=page.limit,
                available=available,
                has_more=page.offset + page.limit < available,
                scope=scope,
            )
        body = ReadResponse(
            outcome="partial" if status == 207 else "ok",
            cli=meta,
            data=data,
            error=ApiError(code="partial_query", message="CLI báo lỗi truy vấn một phần.")
            if status == 207
            else None,
        )
    # Raw stdout/stderr stay separate inside the adapter and are never put in
    # HTTP responses or logs; only validated, selected fields are serialized.
    return JSONResponse(body.model_dump(mode="json"), status_code=status)


@router.get("/status", response_model=ReadResponse)
async def status(request: Request):
    if request.query_params:
        raise HTTPException(422, "status không nhận đường dẫn hoặc tham số tùy ý.")
    return await read_response(request, Operation.STATUS)


@router.get("/snapshots", response_model=ReadResponse)
async def snapshots(request: Request, page: Annotated[PageQuery, Query()]):
    return await read_response(request, Operation.SNAPSHOTS, page)


@router.get("/audit", response_model=ReadResponse)
async def audit(request: Request, page: Annotated[PageQuery, Query()]):
    return await read_response(request, Operation.AUDIT, page)


@router.get("/schedule", response_model=ReadResponse)
async def schedule(request: Request):
    if request.query_params:
        raise HTTPException(422, "schedule chỉ xem trạng thái, không nhận tham số điều khiển.")
    return await read_response(request, Operation.SCHEDULE)
