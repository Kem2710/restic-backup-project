import os
import time
from unittest.mock import patch

import pytest
from conftest import ORIGIN, PASSWORD, login
from fastapi.testclient import TestClient
from sqlalchemy import update

from app.database import Database
from app.main import create_app
from app.manage import main
from app.models import Admin, LoginSession
from app.security import COOKIE_NAME, create_admin, token_digest
from app.settings import Settings


def test_admin_confirmation_hash_and_singleton(database, settings):
    with pytest.raises(ValueError, match="xác nhận"):
        create_admin(database, "admin", PASSWORD, "not-matching")
    with pytest.raises(ValueError, match="12"):
        create_admin(database, "admin", "short", "short")
    create_admin(database, "admin", PASSWORD, PASSWORD)
    with database.sessions() as db:
        row = db.get(Admin, 1)
        assert row.password_hash != PASSWORD
        assert row.password_hash.startswith("$argon2id$")
    with pytest.raises(ValueError, match="thứ hai"):
        create_admin(database, "another", PASSWORD, PASSWORD)
    assert PASSWORD.encode() not in settings.database_path.read_bytes()
    assert settings.runtime_dir.stat().st_mode & 0o777 == 0o700
    assert settings.database_path.stat().st_mode & 0o777 == 0o600


def test_manage_prompts_without_password_argument(settings, database, monkeypatch, capsys):
    monkeypatch.setattr("app.manage.load_settings", lambda: settings)
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    with (
        patch("builtins.input", return_value="admin"),
        patch("getpass.getpass", side_effect=[PASSWORD, "wrong-confirmation"]) as prompt,
    ):
        assert main(["create-admin"]) == 65
        assert prompt.call_count == 2
    assert PASSWORD not in capsys.readouterr().err
    with (
        patch("builtins.input", return_value="admin"),
        patch("getpass.getpass", side_effect=[PASSWORD, PASSWORD]),
    ):
        assert main(["create-admin"]) == 0
    with pytest.raises(SystemExit):
        main(["create-admin", "--password", PASSWORD])


def test_health_and_auth_required(client):
    assert client.get("/healthz").json() == {"status": "ok"}
    for path in [
        "/api/status",
        "/api/snapshots",
        "/api/audit",
        "/api/schedule",
        "/api/auth/session",
    ]:
        assert client.get(path).status_code == 401
    for path in ["/docs", "/redoc", "/openapi.json"]:
        assert client.get(path).status_code == 404
    assert client.get("/login").status_code == 200
    assert client.get("/login.js").status_code == 200
    assert client.get("/healthz", headers={"Host": "evil.example"}).status_code == 400
    r = client.get("/healthz", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in r.headers


def test_login_rotation_cookie_hash_logout(client):
    bootstrap = client.get("/api/auth/csrf")
    preauth_token = client.cookies.get(COOKIE_NAME)
    csrf = bootstrap.json()["csrf_token"]
    old_response = client.get("/api/auth/session")
    assert old_response.status_code == 401
    bad = client.post(
        "/api/auth/login",
        json={"username": "admin", "password": "wrong"},
        headers={"Origin": ORIGIN, "X-CSRF-Token": csrf},
    )
    assert bad.status_code == 401
    assert login(client, username="missing").status_code == 401
    r = login(client)
    assert r.status_code == 200
    token = client.cookies.get(COOKIE_NAME)
    assert token != preauth_token
    cookie = r.headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=strict" in cookie and "Secure" not in cookie
    assert client.get("/api/auth/session").json()["username"] == "admin"
    db = client.app.state.database
    with db.sessions() as session:
        assert session.get(LoginSession, token_digest(preauth_token)) is None
        assert session.get(LoginSession, token_digest(token)) is not None
    assert token.encode() not in client.app.state.settings.database_path.read_bytes()
    csrf = r.json()["csrf_token"]
    assert token not in r.text
    # Login again rotates and revokes the authenticated token too.
    assert login(client).status_code == 200
    assert client.app.state.auth.lookup(token) is None
    token = client.cookies.get(COOKIE_NAME)
    current = client.get("/api/auth/session").json()
    logout = client.post(
        "/api/auth/logout", headers={"Origin": ORIGIN, "X-CSRF-Token": current["csrf_token"]}
    )
    assert logout.status_code == 200
    assert client.get("/api/auth/session").status_code == 401
    assert client.app.state.auth.lookup(token) is None


def test_expiry_and_revoke_all(client, monkeypatch):
    assert login(client).status_code == 200
    with client.app.state.database.sessions.begin() as session:
        session.execute(update(LoginSession).values(expires_at=int(time.time()) - 1))
    assert client.get("/api/auth/session").status_code == 401
    assert login(client).status_code == 200
    monkeypatch.setattr("app.manage.load_settings", lambda: client.app.state.settings)
    assert main(["revoke-sessions"]) == 0
    assert client.get("/api/auth/session").status_code == 401


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Origin": "https://evil.example"},
        {"Origin": "null"},
        {"Origin": ORIGIN, "X-CSRF-Token": "wrong"},
    ],
)
def test_login_origin_and_csrf_rejected(client, headers):
    client.get("/api/auth/csrf")
    r = client.post(
        "/api/auth/login", json={"username": "admin", "password": PASSWORD}, headers=headers
    )
    assert r.status_code == 403
    assert PASSWORD not in r.text


def test_logout_csrf_origin_and_bootstrap_cross_site(client):
    assert (
        client.get("/api/auth/csrf", headers={"Origin": "https://evil.example"}).status_code == 403
    )
    assert client.get("/api/auth/csrf", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert login(client).status_code == 200
    token = client.get("/api/auth/session").json()["csrf_token"]
    assert client.post("/api/auth/logout", headers={"Origin": ORIGIN}).status_code == 403
    assert (
        client.post(
            "/api/auth/logout",
            headers={
                "Origin": "https://evil.example",
                "X-CSRF-Token": token,
            },
        ).status_code
        == 403
    )
    assert client.get("/api/auth/session").status_code == 200


def test_login_limit_persisted(client):
    for _ in range(client.app.state.settings.login_attempts):
        assert login(client, password="wrong").status_code == 401
    assert login(client).status_code == 429
    # New pre-auth cookies and a new AuthService do not reset the SQLite limit.
    from app.security import AuthService

    client.app.state.auth = AuthService(client.app.state.database, client.app.state.settings)
    client.cookies.clear()
    assert login(client).status_code == 429


def test_validation_never_echoes_password_and_input_bounded(client):
    csrf = client.get("/api/auth/csrf").json()["csrf_token"]
    headers = {"Origin": ORIGIN, "X-CSRF-Token": csrf}
    r = client.post(
        "/api/auth/login", json={"password": PASSWORD, "unexpected": PASSWORD}, headers=headers
    )
    assert r.status_code == 422 and PASSWORD not in r.text
    r = client.post("/api/auth/login", content="x" * 20000, headers=headers)
    assert r.status_code == 413
    assert "traceback" not in r.text.lower()


def test_https_cookie(settings, database):
    secure_settings = settings.model_copy(
        update={"origin": "https://127.0.0.1:8000", "cookie_secure": True}
    )
    with TestClient(create_app(secure_settings), base_url=secure_settings.origin) as client:
        r = client.get("/api/auth/csrf")
        assert "Secure" in r.headers["set-cookie"]


def test_runtime_and_settings_guard(settings, tmp_path):
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        Settings(
            runtime_dir=__import__("app.settings", fromlist=["PROJECT_ROOT"]).PROJECT_ROOT
            / "runtime"
        )
    with pytest.raises(ValidationError):
        Settings(backup_config="relative.json")
    with pytest.raises(ValidationError):
        Settings(origin="http://0.0.0.0:8000")
    with pytest.raises(ValidationError):
        Settings(origin=ORIGIN, cookie_secure=True)
    settings.runtime_dir.mkdir(mode=0o755)
    with pytest.raises(ValueError, match="700"):
        Database(settings)
    os.chmod(settings.runtime_dir, 0o700)
    db = Database(settings)
    db.close()
    os.chmod(settings.database_path, 0o644)
    with pytest.raises(ValueError, match="600"):
        Database(settings)
