"""Chrome thật + HTTP + worker + Restic; file/hash chỉ trong dữ liệu /tmp."""

import hashlib
import re
import socket
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
from playwright.sync_api import expect, sync_playwright
from test_jobs import real_demo, worker_process  # noqa: F401
from test_jobs_browser import web_server
from test_restore import restore_demo  # noqa: F401

from app.settings import PROJECT_ROOT


@pytest.mark.browser
def test_restore_real_browser_selected_and_responsive(restore_demo):  # noqa: F811
    settings, database, _, source, _, first, _, v1, _ = restore_demo
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    settings = settings.model_copy(update={"origin": f"http://127.0.0.1:{port}"})
    shots = PROJECT_ROOT / "docs/screenshots"
    with worker_process(settings, database), web_server(settings), sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome", headless=True)
        context = browser.new_context(
            viewport={"width": 1366, "height": 768}, locale="vi-VN", timezone_id="Asia/Ho_Chi_Minh"
        )
        context.grant_permissions(["clipboard-read", "clipboard-write"], origin=settings.origin)
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on(
            "console",
            lambda message: errors.append(message.text) if message.type == "error" else None,
        )
        page.goto(settings.origin + "/login")
        page.locator("#username").fill("admin")
        page.locator("#password").fill("synthetic-password-only")
        page.locator("#login-submit").click()
        page.wait_for_url("**/dashboard")
        expect(page.locator("#backup-button")).to_be_enabled()
        page.locator("#backup-button").click()
        lines = page.locator("#detail-body .path-list>.path-text")
        expect(lines).to_have_count(2)
        first_box, second_box = lines.nth(0).bounding_box(), lines.nth(1).bounding_box()
        assert second_box["y"] >= first_box["y"] + first_box["height"]
        page.screenshot(path=str(shots / "backup-sources-separated.png"), full_page=True)
        page.locator("#close-detail").click()
        page.goto(settings.origin + "/snapshots")
        link = page.locator(f'a[href="/snapshot-files?snapshot={first}"]')
        expect(link).to_be_visible(timeout=15000)
        link.click()
        expect(page.locator(".file-browser")).to_be_visible(timeout=15000)
        cumulative = ""
        for part in source.parts[1:]:
            row = page.locator(".files-table tbody tr").filter(
                has=page.locator("label", has_text=re.compile("^" + re.escape(part) + "$"))
            )
            row.get_by_role("button", name="Mở thư mục").click()
            cumulative += "/" + part
            expect(page.locator(".file-browser .repository-line")).to_have_text(
                cumulative, timeout=15000
            )
        expect(page.locator(".files-table")).to_contain_text("deleted.txt")
        page.locator('input[aria-label="Chọn deleted.txt"]').check()
        expect(page.locator(".restore-selected")).to_be_enabled()
        page.evaluate("document.fonts.ready")
        page.screenshot(path=str(shots / "snapshot-files.png"), full_page=True)
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        page.set_viewport_size({"width": 390, "height": 844})
        expect(page.locator("#sidebar")).to_have_css("transform", "matrix(1, 0, 0, 1, -240, 0)")
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        page.screenshot(path=str(shots / "snapshot-files-mobile.png"), full_page=True)
        page.set_viewport_size({"width": 1366, "height": 768})
        page.locator(".restore-selected").click()
        expect(page.locator("#detail-body")).to_contain_text(first)
        expect(page.locator("#detail-body")).to_contain_text(str(source / "deleted.txt"))
        expect(page.locator("#detail-body")).to_contain_text("Không ghi đè nguồn")
        page.screenshot(path=str(shots / "restore-confirmation.png"), full_page=True)
        with page.expect_response("**/api/jobs/restore") as response:
            page.locator(".confirm-restore").click()
        assert response.value.status == 202
        page.wait_for_url("**/jobs?job=*")
        identifier = parse_qs(urlsplit(page.url).query)["job"][0]
        expect(page.locator("#detail-body")).to_contain_text("Đã hoàn tất", timeout=30000)
        job = page.request.get(settings.origin + "/api/jobs/" + identifier).json()
        assert (
            job["operation"] == "restore"
            and job["state"] == "succeeded"
            and job["cli_exit_code"] == 0
        )
        recovered = Path(job["target_path"]) / str(source / "deleted.txt").lstrip("/")
        assert (
            hashlib.sha256(recovered.read_bytes()).digest()
            == hashlib.sha256(v1["deleted.txt"]).digest()
        )
        assert not (source / "deleted.txt").exists()
        page.screenshot(path=str(shots / "restore-succeeded.png"), full_page=True)
        page.get_by_role("button", name="Sao chép đường dẫn kết quả").click()
        expect(page.locator("#toast-text")).to_contain_text("Đã sao chép đường dẫn kết quả")
        page.locator("#close-detail").click()
        expect(page.locator("#data-area")).to_contain_text("Khôi phục")
        page.screenshot(path=str(shots / "restore-jobs.png"), full_page=True)
        assert not errors, errors
        browser.close()
