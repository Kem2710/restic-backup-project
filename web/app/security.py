"""Argon2id cho mật khẩu; token ngẫu nhiên chỉ được lưu dưới SHA-256."""

import hashlib
import hmac
import re
import secrets
import time
from dataclasses import dataclass

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.sqlite import insert

from .database import Database
from .models import Admin, LoginLimit, LoginSession
from .settings import Settings

COOKIE_NAME = "backupweb_session"
TOKEN_PATTERN = re.compile(r"^[A-Za-z0-9_-]{43}$")
HASHER = PasswordHasher()


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def csrf_for(token: str) -> str:
    # Session entropy is the key; the CSRF value cannot recover the cookie token.
    return hmac.new(token.encode("ascii"), b"backupweb csrf v1", hashlib.sha256).hexdigest()


def validate_password(password: str) -> None:
    if len(password) < 12 or len(password.encode("utf-8")) > 1024:
        raise ValueError("Mật khẩu cần ít nhất 12 ký tự, không quá 1024 byte UTF-8.")


def create_admin(db: Database, username: str, password: str, confirmation: str) -> None:
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", username):
        raise ValueError("Tên quản trị viên chỉ gồm chữ Latin, số, _, . hoặc -.")
    if password != confirmation:
        raise ValueError("Mật khẩu xác nhận không khớp.")
    validate_password(password)
    hashed = HASHER.hash(password)
    with db.sessions.begin() as session:
        if session.get(Admin, 1):
            raise ValueError("Đã có quản trị viên; không tạo tài khoản thứ hai.")
        session.add(Admin(id=1, username=username, password_hash=hashed))


@dataclass(frozen=True)
class Identity:
    username: str | None
    expires_at: int
    token_hash: str


class LoginThrottled(Exception):
    pass


class AuthService:
    def __init__(self, db: Database, settings: Settings):
        self.db = db
        self.settings = settings
        # Constant-work verification for unknown usernames, without a real default account.
        self.dummy_hash = HASHER.hash(secrets.token_urlsafe(32))

    def lookup(self, token: str | None) -> Identity | None:
        if not token or not TOKEN_PATTERN.fullmatch(token):
            return None
        with self.db.sessions() as session:
            row = session.get(LoginSession, token_digest(token))
            if not row or row.expires_at <= int(time.time()):
                return None
            admin = session.get(Admin, row.admin_id) if row.admin_id else None
            return Identity(admin.username if admin else None, row.expires_at, row.token_hash)

    def issue(self, *, authenticated: bool, previous: str | None = None) -> tuple[str, int]:
        token = secrets.token_urlsafe(32)
        now = int(time.time())
        expires = now + (self.settings.session_hours * 3600 if authenticated else 600)
        with self.db.sessions.begin() as session:
            session.execute(delete(LoginSession).where(LoginSession.expires_at <= now))
            if previous and TOKEN_PATTERN.fullmatch(previous):
                session.execute(
                    delete(LoginSession).where(LoginSession.token_hash == token_digest(previous))
                )
            if not authenticated:
                count = session.scalar(
                    select(func.count())
                    .select_from(LoginSession)
                    .where(LoginSession.admin_id.is_(None))
                )
                if count is not None and count >= 256:
                    raise LoginThrottled()
            session.add(
                LoginSession(
                    token_hash=token_digest(token),
                    admin_id=1 if authenticated else None,
                    expires_at=expires,
                )
            )
        return token, expires

    def reserve_login_attempt(self) -> None:
        now = int(time.time())
        # Atomic write first: serializes concurrent attempts across processes.
        with self.db.sessions.begin() as session:
            session.execute(
                insert(LoginLimit)
                .values(
                    id=1,
                    attempts=0,
                    window_end=now + self.settings.login_window_seconds,
                )
                .on_conflict_do_nothing()
            )
            session.execute(
                update(LoginLimit)
                .where(
                    LoginLimit.id == 1,
                    LoginLimit.window_end <= now,
                )
                .values(attempts=0, window_end=now + self.settings.login_window_seconds)
            )
            result = session.execute(
                update(LoginLimit)
                .where(
                    LoginLimit.id == 1,
                    LoginLimit.attempts < self.settings.login_attempts,
                )
                .values(attempts=LoginLimit.attempts + 1)
            )
            if result.rowcount != 1:
                raise LoginThrottled()

    def verify(self, username: str, password: str) -> bool:
        self.reserve_login_attempt()
        with self.db.sessions() as session:
            admin = session.get(Admin, 1)
            valid_user = admin is not None and hmac.compare_digest(
                admin.username.encode(), username.encode()
            )
            try:
                valid_password = HASHER.verify(
                    admin.password_hash if valid_user else self.dummy_hash, password
                )
            except VerificationError:
                return False
            if valid_user and valid_password:
                if HASHER.check_needs_rehash(admin.password_hash):
                    admin.password_hash = HASHER.hash(password)
                    session.commit()
                return True
            return False

    def revoke(self, token: str) -> None:
        with self.db.sessions.begin() as session:
            session.execute(
                delete(LoginSession).where(LoginSession.token_hash == token_digest(token))
            )
