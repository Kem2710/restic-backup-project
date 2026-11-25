"""HTTP/template thật, không giả danh đã kiểm tra bố cục bằng trình duyệt."""

import time

import pytest
from conftest import login
from sqlalchemy import update

from app.models import LoginSession


@pytest.mark.parametrize("page", ["/", "/dashboard", "/snapshots", "/audit", "/schedule"])
def test_pages_require_session(client, page):
    response = client.get(page, follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"] == "/login"
    assert "no-store" in response.headers["cache-control"]
    assert client.get("/api/status").status_code == 401


@pytest.mark.parametrize(
    "page,title",
    [
        ("/dashboard", "Tổng quan"),
        ("/snapshots", "Snapshot"),
        ("/audit", "Nhật ký"),
        ("/schedule", "Lịch sao lưu"),
    ],
)
def test_authenticated_template_has_no_backup_data(client, page, title):
    assert login(client).status_code == 200
    response = client.get(page)
    assert response.status_code == 200
    assert title in response.text and "Restic Backup Console" in response.text
    assert "data-area" in response.text and "Đang tải dữ liệu" in response.text
    assert str(client.app.state.settings.backup_config) not in response.text
    assert "csrf_token" not in response.text and "password_hash" not in response.text
    assert "no-store" in response.headers["cache-control"]
    csp = response.headers["content-security-policy"]
    assert "script-src 'self'" in csp and "font-src 'self'" in csp
    assert "unsafe-inline" not in csp
    assert client.get("/login", follow_redirects=False).headers["location"] == "/dashboard"


def test_page_expiry_and_local_assets(client):
    assert login(client).status_code == 200
    with client.app.state.database.sessions.begin() as db:
        db.execute(update(LoginSession).values(expires_at=int(time.time()) - 1))
    assert client.get("/dashboard", follow_redirects=False).status_code == 303
    assert client.get("/api/status").status_code == 401
    for path in [
        "/static/console.css",
        "/static/dashboard.js",
        "/static/api.js",
        "/static/icons.svg",
        "/static/vendor/bootstrap/bootstrap.min.css",
        "/static/vendor/bootstrap/bootstrap.bundle.min.js",
        "/static/vendor/fonts/NotoSans-Regular.ttf",
    ]:
        response = client.get(path)
        assert response.status_code == 200 and "no-store" in response.headers["cache-control"]
    login_page = client.get("/login").text
    assert "https://" not in login_page and "http://" not in login_page
    assert client.get("/static/../../security.py").status_code == 404
