"""Chrome/HTTP/worker/Restic thật ở runtime tạm; không điều khiển timer thật."""

import json
import socket
import sys
from contextlib import ExitStack, contextmanager
from urllib.parse import parse_qs, urlsplit

import pytest
from playwright.sync_api import expect, sync_playwright
from test_jobs import real_demo, until, worker_process  # noqa: F401
from test_jobs_browser import web_server

from app.settings import PROJECT_ROOT


@contextmanager
def pending_dashboard(settings, source):
    """Giữ lần snapshots đầu tiên để tái hiện điều hướng khi status còn chạy."""
    marker = source.parent / "dashboard-read-started"
    release = source.parent / "release-dashboard-read"
    executable = source.parent / "dashboard-restic-gate"
    executable.write_text(
        f"#!{sys.executable}\nimport os,sys,time\nfrom pathlib import Path\n"
        + f"marker=Path({str(marker)!r});release=Path({str(release)!r})\n"
        + "if 'snapshots' in sys.argv[1:] and not marker.exists():\n"
        + "    marker.touch()\n"
        + "    while not release.exists():time.sleep(0.02)\n"
        + "os.execv('/usr/bin/restic',['/usr/bin/restic',*sys.argv[1:]])\n"
    )
    executable.chmod(0o700)
    try:
        yield settings.model_copy(update={"restic_path": executable}), marker, release
    finally:
        release.touch()


@pytest.mark.browser
def test_real_management_browser_policy_check_retention(real_demo):  # noqa: F811
    settings, database, cli, source, _ = real_demo
    cli("backup")
    (source / "report.txt").write_text("Phiên bản mới để xem trước retention\n")
    cli("backup")
    snapshots = json.loads(cli("snapshots", "--json").stdout)
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    settings = settings.model_copy(
        update={
            "origin": f"http://127.0.0.1:{port}",
            "allow_policy_changes": True,
            "allow_schedule_control": True,
            "allow_maintenance_jobs": True,
        }
    )
    screenshots = PROJECT_ROOT / "docs/screenshots"
    with (
        pending_dashboard(settings, source) as (settings, marker, release),
        worker_process(settings, database),
        web_server(settings),
        sync_playwright() as p,
        ExitStack() as cleanup,
    ):
        # Mở cổng đọc trước khi server teardown, kể cả khi một assertion lỗi.
        cleanup.callback(release.touch)
        browser = p.chromium.launch(channel="chrome", headless=True)
        cleanup.callback(browser.close)
        page = browser.new_page(
            viewport={"width": 1366, "height": 768},
            locale="vi-VN",
            timezone_id="Asia/Ho_Chi_Minh",
        )
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
        page.goto(settings.origin + "/login")
        page.locator("#username").fill("admin")
        page.locator("#password").fill("synthetic-password-only")
        page.locator("#login-submit").click()
        page.wait_for_url("**/dashboard")
        until(marker.exists)
        page.goto(settings.origin + "/policy")
        expect(page.locator("#max_backup_age_hours")).to_be_enabled()
        page.locator("#max_backup_age_hours").fill("7")
        for key, value in [
            ("keep_last", "1"),
            ("keep_daily", "0"),
            ("keep_weekly", "0"),
            ("keep_monthly", "0"),
        ]:
            page.locator("#" + key).fill(value)
        page.get_by_role("button", name="Xem trước thay đổi").click()
        expect(page.locator("#detail-body")).to_contain_text("48 → 7")
        page.screenshot(path=str(screenshots / "policy-confirmation.png"), full_page=True)
        page.locator(".confirm-management").click()
        page.wait_for_url("**/jobs?job=*")
        expect(page.locator("#detail-body")).to_contain_text("Đã hoàn tất", timeout=30000)
        expect(page.locator("#detail-title")).to_have_text("Chi tiết tác vụ đổi chính sách")
        expect(page.locator("#detail-body")).to_contain_text("Thay đổi đã áp dụng")
        assert not release.exists(), "Status cũ vẫn phải bị giữ khi policy đã thành công"
        release.touch()
        page.goto(settings.origin + "/dashboard")
        expect(page.locator("#data-area")).to_contain_text("Ngưỡng 7 giờ")
        page.goto(settings.origin + "/policy")
        expect(page.locator("#max_backup_age_hours")).to_have_value("7")
        page.evaluate("document.fonts.ready")
        page.screenshot(path=str(screenshots / "policy-maintenance.png"), full_page=True)
        page.get_by_role("button", name="Kiểm tra cấu trúc", exact=True).click()
        page.locator(".confirm-management").click()
        page.wait_for_url("**/jobs?job=*")
        expect(page.locator("#detail-body")).to_contain_text("Đã hoàn tất", timeout=30000)
        expect(page.locator("#detail-title")).to_contain_text("kiểm tra cấu trúc kho")
        expect(page.locator("#detail-body")).to_contain_text("Tác vụ không tạo snapshot")
        page.screenshot(path=str(screenshots / "maintenance-check-job.png"), full_page=True)
        page.goto(settings.origin + "/policy")
        page.get_by_role("button", name="Xem trước retention", exact=True).click()
        page.locator(".confirm-management").click()
        page.wait_for_url("**/jobs?job=*")
        expect(page.locator("#detail-body")).to_contain_text("Đã hoàn tất", timeout=30000)
        identifier = parse_qs(urlsplit(page.url).query)["job"][0]
        page.get_by_role("link", name="Xem kết quả retention").click()
        expect(page.locator("#data-area")).to_contain_text("Chỉ xem trước, chưa xóa dữ liệu")
        expect(page.locator(".retention-table tbody tr")).to_have_count(2)
        expect(page.locator("#data-area")).to_contain_text("1 / 1")
        page.screenshot(path=str(screenshots / "retention-preview.png"), full_page=True)
        for path in ("/policy", "/retention-preview?job=" + identifier):
            page.set_viewport_size({"width": 390, "height": 844})
            page.goto(settings.origin + path)
            expect(page.locator("#data-area")).to_have_attribute("aria-busy", "false")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.screenshot(
                path=str(
                    screenshots
                    / ("policy-mobile.png" if path == "/policy" else "retention-preview-mobile.png")
                ),
                full_page=True,
            )
        page.set_viewport_size({"width": 1366, "height": 768})
        page.goto(settings.origin + "/schedule")
        expect(page.locator("#data-area")).to_contain_text(
            "Phạm vi & điều khiển lịch", timeout=15000
        )
        # Không thay timer thật: account có thể chưa cài unit, hoặc có unit
        # không thuộc cấu hình test. Chỉ trường hợp absent cho phép xem trước cài mới.
        scope = page.request.get(settings.origin + "/api/schedule/scope")
        assert scope.status == 200
        state = scope.json()["state"]
        preview = page.get_by_role("button", name="Xem trước lịch")
        if state == "absent":
            expect(preview).to_be_enabled()
        else:
            assert state in {"unverified", "unreachable"}
            expect(preview).to_be_disabled()
        page.screenshot(path=str(screenshots / "schedule-scope.png"), full_page=True)
        assert not errors, errors
    assert json.loads(cli("snapshots", "--json").stdout) == snapshots
