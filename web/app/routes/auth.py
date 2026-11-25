"""CSRF + Origin cho cả login/logout; phiên và giới hạn thử lưu SQLite."""

import hmac
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from starlette.concurrency import run_in_threadpool

from ..schemas import LoginRequest, SessionInfo
from ..security import COOKIE_NAME, AuthService, Identity, LoginThrottled, csrf_for

router = APIRouter(prefix="/api/auth", tags=["auth"])


def service(request: Request) -> AuthService:
    return request.app.state.auth


def set_session_cookie(response: Response, request: Request, token: str, max_age: int) -> None:
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=max_age,
        httponly=True,
        samesite="strict",
        secure=request.app.state.settings.cookie_secure,
        path="/",
    )


def require_admin(request: Request) -> Identity:
    identity = service(request).lookup(request.cookies.get(COOKIE_NAME))
    if not identity or not identity.username:
        raise HTTPException(401, "Cần đăng nhập quản trị viên.")
    return identity


def csrf_identity(request: Request) -> Identity:
    if request.headers.get("origin") != request.app.state.settings.origin:
        raise HTTPException(403, "Origin không được chấp nhận.")
    if request.headers.get("sec-fetch-site") == "cross-site":
        raise HTTPException(403, "Không chấp nhận yêu cầu khác website.")
    raw = request.cookies.get(COOKIE_NAME)
    identity = service(request).lookup(raw)
    supplied = request.headers.get("x-csrf-token", "")
    if not identity or not hmac.compare_digest(supplied.encode(), csrf_for(raw).encode()):
        raise HTTPException(403, "CSRF token không hợp lệ hoặc phiên đã hết hạn.")
    return identity


@router.get("/csrf")
def csrf(request: Request, response: Response):
    # No credentials exposed to another origin via this unauthenticated bootstrap.
    origin = request.headers.get("origin")
    if origin is not None and origin != request.app.state.settings.origin:
        raise HTTPException(403, "Origin không được chấp nhận.")
    if request.headers.get("sec-fetch-site") == "cross-site":
        raise HTTPException(403, "Không chấp nhận yêu cầu khác website.")
    raw = request.cookies.get(COOKIE_NAME)
    identity = service(request).lookup(raw)
    if not identity:
        try:
            raw, _ = service(request).issue(authenticated=False)
        except LoginThrottled:
            raise HTTPException(429, "Quá nhiều phiên chờ; thử lại sau.") from None
        set_session_cookie(response, request, raw, 600)
    return {"csrf_token": csrf_for(raw)}


@router.post("/login", response_model=SessionInfo)
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    _identity: Annotated[Identity, Depends(csrf_identity)],
):
    if request.headers.get("content-type", "").split(";")[0] != "application/json":
        raise HTTPException(415, "Chỉ nhận JSON.")
    try:
        valid = await run_in_threadpool(
            service(request).verify, payload.username, payload.password.get_secret_value()
        )
    except LoginThrottled:
        raise HTTPException(429, "Đã đạt giới hạn thử đăng nhập; thử lại sau.") from None
    if not valid:
        raise HTTPException(401, "Tên đăng nhập hoặc mật khẩu không đúng.")
    token, expires = await run_in_threadpool(
        service(request).issue, authenticated=True, previous=request.cookies.get(COOKIE_NAME)
    )
    set_session_cookie(response, request, token, request.app.state.settings.session_hours * 3600)
    return SessionInfo(username=payload.username, expires_at=expires, csrf_token=csrf_for(token))


@router.get("/session", response_model=SessionInfo)
def current_session(request: Request, identity: Annotated[Identity, Depends(require_admin)]):
    return SessionInfo(
        username=identity.username,
        expires_at=identity.expires_at,
        csrf_token=csrf_for(request.cookies[COOKIE_NAME]),
    )


@router.post("/logout")
def logout(
    request: Request,
    response: Response,
    identity: Annotated[Identity, Depends(require_admin)],
    _csrf: Annotated[Identity, Depends(csrf_identity)],
):
    service(request).revoke(request.cookies[COOKIE_NAME])
    response.delete_cookie(
        COOKIE_NAME,
        path="/",
        httponly=True,
        samesite="strict",
        secure=request.app.state.settings.cookie_secure,
    )
    return {"logged_out": True}
