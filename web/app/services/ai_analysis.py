"""Một lượt AI có xác nhận, sổ yêu cầu SQLite; không dùng worker hoặc khóa kho."""

import asyncio
import json
import time
import uuid

from fastapi import HTTPException
from sqlalchemy import func, select, update

from ..ai_schemas import PROMPT_VERSION
from ..models import AIAnalysis, AIState
from . import jobs
from .ai_diagnostics import emit, exception_type
from .ai_evidence import canonical, changed_components, snapshot
from .ai_provider import ProviderFailure, read_key, readiness, validate_output

MESSAGES = {
    "disabled": "AI đang tắt. Quản trị viên có thể bật quyền riêng trong settings.",
    "model_missing": "Chưa chọn model Gemini phía server.",
    "key_missing": "Chưa cấu hình file API key riêng trên máy chủ.",
    "key_unsafe": "File key chưa đáp ứng vị trí hoặc quyền truy cập an toàn.",
    "key_invalid": "Không đọc được file key hợp lệ. Kiểm tra file tại máy chủ.",
    "key_rejected": "Gemini từ chối key hoặc quyền truy cập. Kiểm tra trong Google AI Studio.",
    "model_unavailable": "Model không khả dụng cho tài khoản. Kiểm tra model trong settings.",
    "quota": "Đã vượt hạn mức dịch vụ Gemini. Kiểm tra quota trước khi xác nhận lần mới.",
    "network": "Không kết nối được Gemini. Kiểm tra mạng; không tự gửi lại.",
    "timeout": "Phân tích vượt thời hạn. Dịch vụ có thể đã nhận yêu cầu; không tự gửi lại.",
    "provider_unavailable": "Gemini chưa sẵn sàng. Yêu cầu gốc không bị thay đổi.",
    "provider_rejected": "Dịch vụ từ chối yêu cầu. Kiểm tra model và cấu hình API tại máy chủ.",
    "invalid_response": (
        "Phản hồi AI không đạt schema, mã bằng chứng hoặc kiểm tra an toàn. "
        "Không lưu nội dung bị từ chối."
    ),
    "interrupted": "Mất kết quả lần gọi AI. Có thể đã tính phí; cần xác nhận mới nếu muốn thử lại.",
}


def data(row):
    lost = row.state == "running" and row.deadline_at + 30 < int(time.time())
    return {
        "id": row.id,
        "job_id": row.job_id,
        "state": "interrupted" if lost else row.state,
        "provider": row.provider,
        "model": row.model,
        "prompt_version": row.prompt_version,
        "fingerprint": row.fingerprint,
        "created_at": row.created_at,
        "finished_at": row.finished_at,
        "retry_of": row.retry_of,
        "payload": json.loads(row.evidence_json),
        "request": json.loads(row.request_json),
        "result": json.loads(row.result_json) if row.result_json else None,
        "error_code": "interrupted" if lost else row.error_code,
        "message": MESSAGES["interrupted"] if lost else MESSAGES.get(row.error_code),
        "provider_label": "Gemini" if row.provider == "gemini" else "Provider giả · kiểm thử",
    }


def expire(session):
    now = int(time.time())
    session.execute(
        update(AIAnalysis)
        .where(AIAnalysis.state == "running", AIAnalysis.deadline_at + 30 < now)
        .values(state="interrupted", error_code="interrupted", finished_at=now)
    )


def get(database, identifier):
    jobs.require_schema(database)
    with database.sessions() as session:
        row = session.get(AIAnalysis, identifier)
        if not row:
            raise HTTPException(404, "Không có phân tích này.")
        return data(row)


def preview(database, settings, job_id, retry_of=""):
    if retry_of:
        jobs.validate_key(retry_of)
    result = snapshot(database, settings, job_id, retry_of)
    with database.sessions() as session:
        latest = session.scalar(
            select(AIAnalysis)
            .where(AIAnalysis.job_id == job_id)
            .order_by(AIAnalysis.created_at.desc(), AIAnalysis.id.desc())
            .limit(1)
        )
        saved = data(latest) if latest else None
        if retry_of:
            old = session.get(AIAnalysis, retry_of)
            if (
                not old
                or old.job_id != job_id
                or data(old)["state"] not in {"failed", "interrupted"}
            ):
                raise HTTPException(409, "Lần phân tích trước chưa đủ điều kiện gửi lại.")
    state = readiness(settings)
    changes = (
        changed_components(
            saved["request"], result["request"], saved["prompt_version"], PROMPT_VERSION
        )
        if saved
        else []
    )
    return {
        **result,
        "enabled": settings.allow_ai_analysis,
        "availability": state,
        "message": MESSAGES.get(state),
        "model": settings.ai_model or None,
        "provider": "Gemini",
        "prompt_version": PROMPT_VERSION,
        "retry_of": retry_of,
        "latest": saved,
        "evidence_changed": bool(changes),
        "changed_components": changes,
    }


def reserve(database, settings, requester, key, job_id, body, provider_label, provider_name):
    jobs.require_schema(database)
    if not settings.allow_ai_analysis:
        raise HTTPException(403, {"code": "ai_disabled", "message": MESSAGES["disabled"]})
    jobs.validate_key(key)
    if body.retry_of:
        jobs.validate_key(body.retry_of)
    with database.sessions() as session:
        previous = session.scalar(
            select(AIAnalysis).where(
                AIAnalysis.requester == requester, AIAnalysis.idempotency_key == key
            )
        )
        if previous:
            if (
                previous.job_id != job_id
                or previous.fingerprint != body.confirmation_fingerprint
                or previous.retry_of != body.retry_of
            ):
                raise HTTPException(409, "Khóa xác nhận đã dùng cho yêu cầu khác.")
            return data(previous), None
    evidence = snapshot(database, settings, job_id, body.retry_of)
    if not evidence["eligible"]:
        raise HTTPException(409, "Tác vụ chưa kết thúc; chưa thể phân tích.")
    if body.confirmation_fingerprint != evidence["fingerprint"]:
        raise HTTPException(
            409,
            {
                "code": "ai_evidence_changed",
                "message": "Bằng chứng hoặc model đã đổi. Xem trước và xác nhận lại.",
            },
        )
    if not settings.ai_model:
        raise HTTPException(503, {"code": "model_missing", "message": MESSAGES["model_missing"]})
    try:
        key_value = read_key(settings)
    except ProviderFailure as failure:
        raise HTTPException(
            503, {"code": failure.code, "message": MESSAGES[failure.code]}
        ) from None
    with database.sessions.begin() as session:
        session.execute(
            update(AIState).where(AIState.id == 1).values(revision=AIState.revision + 1)
        )
        expire(session)
        previous = session.scalar(
            select(AIAnalysis).where(
                AIAnalysis.requester == requester, AIAnalysis.idempotency_key == key
            )
        )
        if previous:
            if previous.job_id != job_id or previous.fingerprint != body.confirmation_fingerprint:
                raise HTTPException(409, "Khóa xác nhận đã dùng cho yêu cầu khác.")
            return data(previous), None
        same = session.scalar(
            select(AIAnalysis).where(
                AIAnalysis.job_id == job_id, AIAnalysis.fingerprint == body.confirmation_fingerprint
            )
        )
        if same:
            return data(same), None
        if body.retry_of:
            old = session.get(AIAnalysis, body.retry_of)
            if (
                not old
                or old.job_id != job_id
                or data(old)["state"] not in {"failed", "interrupted"}
            ):
                raise HTTPException(409, "Lần phân tích trước chưa đủ điều kiện gửi lại.")
        active = session.scalar(
            select(func.count()).select_from(AIAnalysis).where(AIAnalysis.state == "running")
        )
        if active >= settings.ai_concurrency:
            raise HTTPException(
                429,
                {
                    "code": "ai_busy",
                    "message": "Đang có phân tích AI khác. Chờ hoàn tất trước khi xác nhận.",
                },
            )
        recent = session.scalar(
            select(func.count())
            .select_from(AIAnalysis)
            .where(AIAnalysis.created_at >= int(time.time()) - 3600)
        )
        if recent >= settings.ai_requests_per_hour:
            raise HTTPException(
                429,
                {
                    "code": "ai_rate_limit",
                    "message": "Đã đạt giới hạn yêu cầu AI trong một giờ tại máy chủ.",
                },
            )
        now = int(time.time())
        row = AIAnalysis(
            id=str(uuid.uuid4()),
            job_id=job_id,
            requester=requester,
            idempotency_key=key,
            fingerprint=evidence["fingerprint"],
            provider=provider_name,
            model=settings.ai_model,
            prompt_version=PROMPT_VERSION,
            retry_of=body.retry_of,
            created_at=now,
            deadline_at=now + int(settings.ai_timeout_seconds) + 1,
            state="running",
            evidence_json=canonical(evidence["payload"]),
            request_json=canonical(evidence["request"]),
        )
        session.add(row)
        session.flush()
        result = data(row)
        result["provider_label"] = provider_label
        return result, key_value


def finish(database, identifier, state, result=None, error=None):
    started = time.monotonic()
    emit("finish_started", identifier=identifier)
    changed = False
    try:
        with database.sessions.begin() as session:
            row = session.get(AIAnalysis, identifier)
            if row and row.state == "running":
                row.state = state
                row.result_json = canonical(result) if result else None
                row.error_code = error
                row.finished_at = int(time.time())
                changed = True
    except Exception as failure:
        emit(
            "finish_failed",
            identifier=identifier,
            elapsed_ms=int((time.monotonic() - started) * 1000),
            error=exception_type(failure),
            error_code=error,
        )
        raise HTTPException(
            503,
            {
                "code": "ai_persistence_failed",
                "message": (
                    "Không lưu được trạng thái phân tích. Kiểm tra phân tích đã lưu và log "
                    "máy chủ trước khi gửi mới; dịch vụ có thể đã tính phí."
                ),
            },
        ) from None
    # Chỉ ghi committed sau khi context manager đã commit thành công.
    emit(
        "finish_committed" if changed else "finish_not_running",
        identifier=identifier,
        elapsed_ms=int((time.monotonic() - started) * 1000),
        error_code=error,
    )


async def analyze(database, settings, provider, requester, key, job_id, body):
    row, secret = reserve(
        database, settings, requester, key, job_id, body, provider.label, provider.name
    )
    if secret is None:
        emit("reused", identifier=row["id"])
        return row
    started = time.monotonic()

    def diagnostic(
        stage,
        *,
        error=None,
        sdk_status=None,
        error_code=None,
        reason=None,
        fields=None,
        category=None,
        category_source=None,
    ):
        emit(
            stage,
            identifier=row["id"],
            job_id=row["job_id"],
            elapsed_ms=int((time.monotonic() - started) * 1000),
            error=error,
            sdk_status=sdk_status,
            error_code=error_code,
            reason=reason,
            field_paths=fields,
            category=category,
            category_source=category_source,
        )

    diagnostic("reserved")
    result = None
    state = "succeeded"
    error_code = None
    try:
        diagnostic("provider_started")
        raw = await asyncio.wait_for(
            provider.generate(settings, secret, row["payload"]), settings.ai_timeout_seconds
        )
        diagnostic("provider_returned")
        result = validate_output(raw, row["payload"], settings, secret)
        diagnostic("output_validated")
    except ProviderFailure as failure:
        diagnostic(
            "provider_failed",
            error=failure.exception_type,
            sdk_status=failure.sdk_status,
            error_code=failure.code,
            reason=failure.reason,
            fields=failure.field_paths,
            category=failure.category,
            category_source=failure.category_source,
        )
        state = "failed"
        error_code = failure.code if failure.code in MESSAGES else "provider_unavailable"
    except TimeoutError as failure:
        diagnostic("application_timeout", error=exception_type(failure), error_code="timeout")
        state, error_code = "failed", "timeout"
    except asyncio.CancelledError as failure:
        diagnostic("cancelled", error=exception_type(failure), error_code="interrupted")
        finish(database, row["id"], "interrupted", error="interrupted")
        raise
    except Exception as failure:
        diagnostic(
            "unexpected_error", error=exception_type(failure), error_code="provider_unavailable"
        )
        state, error_code = "failed", "provider_unavailable"
    finally:
        secret = None
    # Lỗi commit không phải lỗi Gemini: không tự gọi finish lần hai hoặc gọi lại provider.
    finish(database, row["id"], state, result=result, error=error_code)
    result = get(database, row["id"])
    result["provider_label"] = provider.label
    return result
