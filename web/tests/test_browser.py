"""Chrome thật. Ảnh bàn giao dùng dữ liệu Restic thật trong HOME tạm riêng."""

import copy
import json
import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest
from playwright.sync_api import expect, sync_playwright

from app.database import Database
from app.security import create_admin
from app.settings import PROJECT_ROOT, Settings

pytestmark = pytest.mark.browser
TEST_PASSWORD = "synthetic-browser-pass-only"


@pytest.fixture(scope="module")
def browser_server(tmp_path_factory):
    if not shutil.which("google-chrome"):
        pytest.skip("Chưa có Chrome; không nhận test HTTP là kiểm tra trực quan.")
    root = tmp_path_factory.mktemp("console-browser")
    home = root / "home"
    home.mkdir()
    prepared = subprocess.run(
        ["bash", str(PROJECT_ROOT / "scripts/prepare-web-demo.sh")],
        env={**os.environ, "HOME": str(home)},
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )
    filename = Path(
        next(
            line.removeprefix("Settings: ")
            for line in prepared.stdout.splitlines()
            if line.startswith("Settings: ")
        )
    )
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    raw = json.loads(filename.read_text())
    raw["origin"] = f"http://127.0.0.1:{port}"
    raw["login_attempts"] = 50
    filename.write_text(json.dumps(raw))
    settings = Settings(**raw)
    db = Database(settings)
    db.initialize()
    create_admin(db, "demo-admin", TEST_PASSWORD, TEST_PASSWORD)
    db.close()
    server = subprocess.Popen(
        [sys.executable, "-m", "app.manage", "serve"],
        env={
            **os.environ,
            "PYTHONPATH": str(PROJECT_ROOT / "web"),
            "BACKUPWEB_SETTINGS": str(filename),
        },
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        for _ in range(200):
            if server.poll() is not None:
                raise AssertionError("Server exited")
            try:
                if (
                    httpx.get(raw["origin"] + "/healthz", timeout=0.2, trust_env=False).status_code
                    == 200
                ):
                    break
            except httpx.TransportError:
                pass
            time.sleep(0.02)
        else:
            raise AssertionError("Server not ready")
        with sync_playwright() as p:
            browser = p.chromium.launch(channel="chrome", headless=True)
            yield browser, raw["origin"], settings
            browser.close()
    finally:
        server.terminate()
        server.wait(timeout=10)


@pytest.fixture
def page(browser_server):
    browser, origin, _ = browser_server
    context = browser.new_context(
        viewport={"width": 1366, "height": 768}, locale="vi-VN", timezone_id="Asia/Ho_Chi_Minh"
    )
    page = context.new_page()
    page.goto(origin + "/login")
    yield page, origin
    context.close()


def sign_in(page, origin):
    page.locator("#username").fill("demo-admin")
    page.locator("#password").fill(TEST_PASSWORD)
    with page.expect_request("**/api/auth/login"):
        page.locator("#login-submit").click()
    page.wait_for_url(origin + "/dashboard")
    expect(page.locator("#data-area")).to_have_attribute("aria-busy", "false")
    page.locator("#auto-refresh").uncheck()


def settle(page):
    expect(page.locator("#data-area")).to_have_attribute("aria-busy", "false")
    page.evaluate("document.fonts.ready")


def no_horizontal_overflow(page):
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_real_pages_screenshots_responsive_and_logout(page, browser_server):
    page, origin = page
    errors = []
    external = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on(
        "console", lambda message: errors.append(message.text) if message.type == "error" else None
    )
    page.on(
        "request",
        lambda request: (
            external.append(request.url) if not request.url.startswith(origin) else None
        ),
    )
    shots = PROJECT_ROOT / "docs/screenshots"
    shots.mkdir(exist_ok=True)
    page.goto(origin + "/login")
    page.evaluate("document.fonts.ready")
    no_horizontal_overflow(page)
    page.screenshot(path=str(shots / "login.png"), full_page=True)
    page.set_viewport_size({"width": 390, "height": 844})
    no_horizontal_overflow(page)
    page.screenshot(path=str(shots / "login-mobile.png"), full_page=True)
    page.set_viewport_size({"width": 1366, "height": 768})
    page.locator("#password").fill("synthetic-visibility-test")
    page.locator("#toggle-password").click()
    expect(page.locator("#password")).to_have_attribute("type", "text")
    page.locator("#toggle-password").click()
    expect(page.locator("#password")).to_have_attribute("type", "password")
    page.locator("#password").fill("")
    sign_in(page, origin)
    expect(page.locator("#data-area")).to_contain_text("Còn mới")
    _, _, settings = browser_server
    log = settings.backup_state / "events.jsonl"
    log_before = log.read_bytes()
    cfg_before = settings.backup_config.read_bytes()
    repo = Path(json.loads(settings.backup_config.read_text())["repository"])
    snapshot_ids = sorted(p.name for p in (repo / "snapshots").iterdir())
    for key in ["dashboard", "snapshots", "audit", "schedule"]:
        page.goto(origin + "/" + key)
        settle(page)
        no_horizontal_overflow(page)
        page.screenshot(path=str(shots / (key + ".png")), full_page=True)
        for width, height in [(1920, 1080), (768, 900), (390, 844)]:
            page.set_viewport_size({"width": width, "height": height})
            no_horizontal_overflow(page)
        page.wait_for_function(
            "() => document.querySelector('#sidebar').getBoundingClientRect().right <= 0"
        )
        page.screenshot(path=str(shots / (key + "-mobile.png")), full_page=True)
        page.set_viewport_size({"width": 1366, "height": 768})
    page.goto(origin + "/snapshots")
    settle(page)
    page.get_by_role("button", name="Xem chi tiết").first.click()
    expect(page.locator("#detail-dialog")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.locator("#detail-dialog")).not_to_be_visible()
    page.context.grant_permissions(["clipboard-read", "clipboard-write"])
    page.get_by_role("button", name="Sao chép ID", exact=True).first.click()
    expect(page.locator("#feedback-toast")).to_contain_text("Đã sao chép ID đầy đủ")
    copied = page.evaluate("navigator.clipboard.readText()")
    assert len(copied) == 64
    expect(page.locator("#feedback-toast")).not_to_be_visible()
    page.locator("#refresh-button").click()
    settle(page)
    for size in [(1920, 1080), (768, 900), (390, 844)]:
        page.set_viewport_size({"width": size[0], "height": size[1]})
        no_horizontal_overflow(page)
    page.locator("#sidebar-toggle").click()
    expect(page.locator("#sidebar")).to_have_class("sidebar open")
    page.keyboard.press("Escape")
    expect(page.locator("#sidebar")).to_have_class("sidebar")
    page.wait_for_function(
        "() => document.querySelector('#sidebar').getBoundingClientRect().right <= 0"
    )
    page.screenshot(path=str(shots / "snapshots-mobile.png"), full_page=True)
    assert log.read_bytes() == log_before and settings.backup_config.read_bytes() == cfg_before
    assert sorted(p.name for p in (repo / "snapshots").iterdir()) == snapshot_ids
    page.set_viewport_size({"width": 1366, "height": 768})
    page.locator("#account-toggle").click()
    page.locator("#logout-button").click()
    page.wait_for_url("**/login?expired=1")
    assert page.request.get(origin + "/api/status").status == 401
    assert not errors, errors
    assert not external, external


@pytest.mark.parametrize("state", ["unknown", "overdue"])
def test_overview_states_and_partial_report(page, state):
    page, origin = page
    sign_in(page, origin)
    payload = page.request.get(origin + "/api/status").json()
    payload["data"]["freshness"]["state"] = state
    payload["outcome"] = "partial"
    payload["cli"]["exit_code"] = 70
    payload["data"]["query_exit_code"] = 70
    page.route("**/api/status", lambda route: route.fulfill(status=207, json=payload))
    page.locator("#refresh-button").click()
    settle(page)
    expect(page.locator("#query-notice")).to_contain_text("Báo cáo một phần")
    expect(page.locator(".metric-value").nth(1)).to_have_text(
        "Chưa xác minh" if state == "unknown" else "Đã quá hạn"
    )


@pytest.mark.parametrize("status", [403, 429, 502, 503, 504])
def test_refresh_errors_keep_labelled_stale_data(page, status):
    page, origin = page
    sign_in(page, origin)
    page.route(
        "**/api/status", lambda route: route.fulfill(status=status, json={"detail": "synthetic"})
    )
    page.locator("#refresh-button").click()
    settle(page)
    expect(page.locator("#query-notice")).to_contain_text("Dữ liệu cũ")
    expect(page.locator("#last-updated")).to_contain_text("Dữ liệu cũ")
    expect(page.locator("#data-area")).to_contain_text("Kho & nguồn dữ liệu")


def test_network_and_malformed_response_stale(page):
    page, origin = page
    sign_in(page, origin)
    page.route("**/api/status", lambda route: route.abort())
    page.locator("#refresh-button").click()
    settle(page)
    expect(page.locator("#query-notice")).to_contain_text("Dữ liệu cũ")
    page.unroute("**/api/status")
    page.route(
        "**/api/status",
        lambda route: route.fulfill(status=200, content_type="application/json", body="{}"),
    )
    page.locator("#refresh-button").click()
    settle(page)
    expect(page.locator("#query-notice")).to_contain_text("hợp đồng")


def test_tables_pagination_empty_and_xss(page):
    page, origin = page
    sign_in(page, origin)
    actual = page.request.get(origin + "/api/snapshots?limit=10").json()
    row = actual["data"]["items"][0]
    payload = copy.deepcopy(actual)
    payload["data"].update(items=[row] * 10, available=12, has_more=True, offset=0, limit=10)

    def snapshot_route(route):
        response = copy.deepcopy(payload)
        if "offset=10" in route.request.url:
            response["data"].update(items=[row] * 2, offset=10, has_more=False)
        response["data"]["items"][0]["paths"] = [
            '<img src=x onerror="window.uiXss=true">' + "a" * 250
        ]
        route.fulfill(status=200, json=response)

    page.route("**/api/snapshots?*", snapshot_route)
    page.goto(origin + "/snapshots")
    settle(page)
    expect(page.locator("tbody tr")).to_have_count(10)
    page.get_by_role("button", name="Trang sau").click()
    settle(page)
    expect(page.locator("tbody tr")).to_have_count(2)
    expect(page.locator("#data-area")).to_contain_text("Hiển thị 11–12 / 12")
    assert page.evaluate("window.uiXss") is None
    assert page.locator("#data-area img").count() == 0
    no_horizontal_overflow(page)
    page.unroute("**/api/snapshots?*")
    payload["data"].update(items=[], available=0, has_more=False, offset=0)
    page.route("**/api/snapshots?*", lambda route: route.fulfill(status=200, json=payload))
    page.goto(origin + "/snapshots")
    settle(page)
    expect(page.locator("#data-area")).to_contain_text("Chưa có snapshot")
    page.goto(origin + "/audit")
    settle(page)
    expect(page.locator("#data-area")).to_contain_text("Không phải toàn bộ lịch sử")


def test_session_expiry_clears_data_and_stops_polling(page):
    page, origin = page
    sign_in(page, origin)
    page.route(
        "**/api/auth/session", lambda route: route.fulfill(status=401, json={"detail": "expired"})
    )
    page.locator("#refresh-button").click()
    page.wait_for_url("**/login?expired=1")
    assert page.locator("#data-area").count() == 0
    expect(page.locator("#login-notice")).to_contain_text("Phiên đã kết thúc")


def test_schedule_disabled_missing_and_bus_error(page):
    page, origin = page
    sign_in(page, origin)
    payload = {
        "outcome": "ok",
        "cli": {"operation": "schedule", "exit_code": 0, "stderr_present": False},
        "data": {
            "manager": "reachable",
            "query_exit_code": 0,
            "timer": {
                "state": "inactive",
                "load_state": "loaded",
                "unit_file_state": "disabled",
                "active_state": "inactive",
                "next_trigger": None,
            },
            "service": {
                "state": "succeeded",
                "active_state": "inactive",
                "exit_code": 0,
                "result": "success",
            },
        },
        "error": None,
    }
    page.route("**/api/schedule", lambda route: route.fulfill(status=200, json=payload))
    page.goto(origin + "/schedule")
    settle(page)
    expect(page.locator("#data-area")).to_contain_text("Đã tắt")
    expect(page.locator("#data-area")).to_contain_text("Đã hoàn tất")
    assert "1970" not in page.locator("#data-area").inner_text()
    payload["data"]["timer"] = {"state": "not_installed", "load_state": "not-found"}
    payload["data"]["service"]["state"] = "not_run_in_current_manager"
    page.locator("#refresh-button").click()
    settle(page)
    expect(page.locator("#data-area")).to_contain_text("Chưa cài đặt")
    expect(page.locator("#data-area")).to_contain_text("Chưa xác minh (Result: success)")
    page.unroute("**/api/schedule")
    page.route("**/api/schedule", lambda route: route.fulfill(status=502, json={"detail": "bus"}))
    page.locator("#refresh-button").click()
    settle(page)
    expect(page.locator("#query-notice")).to_contain_text("Dữ liệu cũ")


def test_login_error_pending_and_no_duplicate_submit(page):
    page, _origin = page
    pending = []
    page.route("**/api/auth/login", lambda route: pending.append(route))
    page.locator("#username").fill("demo-admin")
    page.locator("#password").fill("synthetic-wrong-password")
    page.locator("#login-submit").click()
    expect(page.locator("#login-submit")).to_be_disabled()
    page.evaluate("() => document.querySelector('#login-form').requestSubmit()")
    for _ in range(50):
        if pending:
            break
        page.wait_for_timeout(10)
    assert len(pending) == 1
    pending[0].fulfill(status=401, json={"detail": "synthetic"})
    expect(page.locator("#login-notice")).to_contain_text("Tên đăng nhập hoặc mật khẩu chưa đúng")
    expect(page.locator("#password")).to_have_value("")
    expect(page.locator("#login-submit")).to_be_enabled()


def test_polling_current_page_hidden_backoff_and_no_overlap(page):
    page, origin = page
    page.clock.install()
    sign_in(page, origin)
    payload = page.request.get(origin + "/api/status").json()
    count = []

    def failure(route):
        count.append(1)
        route.fulfill(status=503, json={"detail": "busy"})

    page.route("**/api/status", failure)
    page.locator("#auto-refresh").check()
    with page.expect_request("**/api/status"):
        page.clock.run_for(31000)
    settle(page)
    assert len(count) == 1
    page.clock.run_for(30000)
    assert len(count) == 1  # Backoff is 60 seconds, not another 30-second query.
    with page.expect_request("**/api/status"):
        page.clock.run_for(31000)
    settle(page)
    assert len(count) == 2
    # Visibility fixture tests the real event handler without changing OS clock.
    page.evaluate("""() => {
      Object.defineProperty(document, 'hidden', {configurable:true, get:()=>true});
      document.dispatchEvent(new Event('visibilitychange'));
    }""")
    page.clock.run_for(180000)
    assert len(count) == 2
    page.unroute("**/api/status")
    pending = []
    page.route("**/api/status", lambda route: pending.append(route))
    page.evaluate("""() => {
      Object.defineProperty(document, 'hidden', {configurable:true, get:()=>false});
      document.dispatchEvent(new Event('visibilitychange'));
    }""")
    expect(page.locator("#refresh-button")).to_be_disabled()
    page.evaluate("""() => {
      document.querySelector('#refresh-button').click();
      document.querySelector('#refresh-button').click();
    }""")
    page.wait_for_function("() => document.querySelector('#refresh-button').disabled")
    # Yield protocol messages until the held request reaches the route handler.
    with page.expect_response("**/api/status"):
        for _ in range(50):
            if pending:
                break
            page.wait_for_timeout(10)
        assert len(pending) == 1
        pending[0].fulfill(status=200, json=payload)
    settle(page)


def test_audit_html_is_text_and_reduced_motion(page):
    page, origin = page
    sign_in(page, origin)
    payload = page.request.get(origin + "/api/audit?limit=10").json()
    html = '<img src=x onerror="window.auditXss=true">'
    payload["data"]["items"][0]["timestamp"] = html
    payload["data"]["items"][0]["scope"]["repository"] = html
    page.route("**/api/audit?*", lambda route: route.fulfill(status=200, json=payload))
    page.goto(origin + "/audit")
    settle(page)
    expect(page.locator("tbody")).to_contain_text(html)
    assert page.locator("#data-area img").count() == 0
    page.get_by_role("button", name="Xem chi tiết").first.click()
    expect(page.locator("#detail-body")).to_contain_text(html)
    assert page.locator("#detail-body img").count() == 0
    assert page.evaluate("window.auditXss") is None
    page.keyboard.press("Escape")
    page.emulate_media(reduced_motion="reduce")
    duration = page.locator("#sidebar").evaluate(
        "(node) => getComputedStyle(node).transitionDuration"
    )
    assert float(duration.rstrip("s")) <= 0.001
