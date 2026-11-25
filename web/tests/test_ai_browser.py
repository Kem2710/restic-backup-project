"""Chrome + HTTP thật, provider giả được gắn riêng tại server test; không Gemini thật."""

import json
import os
import socket
import subprocess
import sys
import time
from contextlib import contextmanager

import httpx
import pytest
from playwright.sync_api import expect, sync_playwright
from test_ai import KEY, make_job
from test_jobs import real_demo, until  # noqa: F401

from app.settings import PROJECT_ROOT


@contextmanager
def server(settings, root):
    config = root / "settings.json"
    config.write_text(settings.model_dump_json())
    config.chmod(0o600)
    process = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "ai_browser_server:create",
            "--factory",
            "--host",
            "127.0.0.1",
            "--port",
            settings.origin.rsplit(":", 1)[1],
            "--no-access-log",
            "--log-level",
            "critical",
        ],
        env={
            **os.environ,
            "PYTHONPATH": str(PROJECT_ROOT / "web/tests") + os.pathsep + str(PROJECT_ROOT / "web"),
            "BACKUPWEB_SETTINGS": str(config),
            "BACKUPWEB_TEST_AI_ROOT": str(root),
        },
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:

        def ready():
            assert process.poll() is None
            try:
                return (
                    httpx.get(
                        settings.origin + "/healthz", trust_env=False, timeout=0.3
                    ).status_code
                    == 200
                )
            except httpx.TransportError:
                return False

        until(ready)
        yield
    finally:
        process.terminate()
        process.wait(8)


@pytest.mark.browser
def test_ai_confirm_results_errors_keyboard_responsive_fake_provider(real_demo):  # noqa: F811
    settings, db, cli, source, _ = real_demo
    root = source.parent / "browser-ai"
    root.mkdir()
    key = root / "key"
    key.write_text(KEY)
    key.chmod(0o600)
    mode = root / "mode.json"
    mode.write_text('{"mode":"success"}')
    with socket.socket() as port:
        port.bind(("127.0.0.1", 0))
        number = port.getsockname()[1]
    settings = settings.model_copy(
        update={
            "allow_ai_analysis": True,
            "ai_key_file": key,
            "ai_model": "test-fixture-model",
            "origin": f"http://127.0.0.1:{number}",
            "ai_requests_per_hour": 10,
        }
    )
    job = make_job(db, settings, created_at=int(time.time()) - 172800)
    for _ in range(12):
        make_job(db, settings)
    shots = PROJECT_ROOT / "docs/screenshots"
    with server(settings, root), sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        try:
            page = browser.new_page(
                viewport={"width": 1366, "height": 768},
                locale="vi-VN",
                timezone_id="Asia/Ho_Chi_Minh",
            )

            def shot(name):
                # Full-page screenshot cần gốc trang, tránh fixed sidebar theo scrollY cũ.
                page.evaluate("window.scrollTo(0,0)")
                page.screenshot(path=str(shots / name), full_page=True)

            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
            page.goto(settings.origin + "/login")
            page.locator("#username").fill("admin")
            page.locator("#password").fill("synthetic-password-only")
            page.locator("#login-submit").click()
            page.wait_for_url("**/dashboard")
            page.goto(settings.origin + "/jobs?job=" + job)
            expect(page.locator("#detail-body")).to_contain_text(job)
            page.get_by_role("link", name="Phân tích bằng AI", exact=True).click()
            expect(page.locator("#data-area")).to_contain_text(
                "Chưa đủ dữ liệu để xác định nguyên nhân"
            )
            assert not (root / "calls.jsonl").exists()
            assert not page.locator(".ai-disclosure").first.evaluate("(node)=>node.open")
            page.get_by_text("Xem dữ liệu gửi", exact=True).click()
            expect(page.locator(".ai-payload")).not_to_contain_text(KEY)
            page.get_by_text("Xem dữ liệu gửi", exact=True).click()
            shot("ai-confirmation.png")
            page.get_by_role("button", name="Gửi phân tích", exact=True).evaluate(
                "(node)=>{node.click();node.click();}"
            )
            expect(page.locator(".ai-processing")).to_be_visible()
            shot("ai-processing.png")
            page.wait_for_url("**/ai-analysis?job=*&analysis=*")
            expect(page.locator("#data-area")).to_contain_text("Phân tích đã lưu")
            expect(page.locator("#data-area")).to_contain_text("Kết quả dùng provider giả")
            assert len((root / "calls.jsonl").read_text().splitlines()) == 1
            shot("ai-result-insufficient.png")
            first = page.locator(".ai-evidence-link").first
            first.focus()
            page.keyboard.press("Enter")
            assert page.url.endswith("#evidence-E1")
            expect(page.locator("#evidence-E1")).to_be_in_viewport()
            page.set_viewport_size({"width": 390, "height": 844})
            until(
                lambda: (
                    page.locator("#sidebar").evaluate(
                        "(node)=>new DOMMatrixReadOnly(getComputedStyle(node).transform).m41"
                    )
                    <= -230
                )
            )
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            shot("ai-result-mobile.png")
            page.set_viewport_size({"width": 1366, "height": 768})
            for failure in ("network", "quota", "invalid", "timeout", "xss"):
                mode.write_text(json.dumps({"mode": failure}))
                current = make_job(db, settings)
                page.goto(settings.origin + "/ai-analysis?job=" + current)
                with page.expect_response("**/api/jobs/*/ai") as post_response:
                    page.get_by_role("button", name="Gửi phân tích", exact=True).click()
                assert post_response.value.status == 200, post_response.value.text()
                page.wait_for_url("**/ai-analysis?job=*&analysis=*")
                expected = {
                    "network": "Không kết nối được Gemini",
                    "quota": "Đã vượt hạn mức",
                    "invalid": "Phản hồi AI không đạt",
                    "timeout": "Phân tích vượt thời hạn",
                    "xss": "<img src=x onerror=alert(1)>",
                }[failure]
                expect(page.locator("#data-area")).to_contain_text(expected)
                if failure == "xss":
                    assert page.locator("#data-area img").count() == 0
                else:
                    shot(f"ai-error-{failure}.png")
            mode.write_text(json.dumps({"mode": "success"}))
            known = make_job(
                db,
                settings,
                state="incomplete",
                cli_exit_code=3,
                diagnostics_json=json.dumps(
                    {"signals": ["source_permission_denied"], "raw_output_stored": False}
                ),
            )
            page.goto(settings.origin + "/ai-analysis?job=" + known)
            page.get_by_role("button", name="Gửi phân tích", exact=True).click()
            page.wait_for_url("**/ai-analysis?job=*&analysis=*")
            expect(page.locator("#data-area")).to_contain_text("Quyền truy cập nguồn có thể")
            shot("ai-result-with-evidence.png")
            # Hai trạng thái availability này chỉ mô phỏng HTTP cho UI; backend có test riêng.
            async_url = "**/api/jobs/*/ai?retry_of="

            def unavailable(route):
                response = route.fetch()
                payload = response.json()
                payload.update(
                    availability="key_missing",
                    message="Chưa cấu hình file API key riêng trên máy chủ.",
                    latest=None,
                )
                route.fulfill(response=response, json=payload)

            page.route(async_url, unavailable)
            page.goto(settings.origin + "/ai-analysis?job=" + job + "&new=1")
            expect(page.get_by_role("button", name="Gửi phân tích", exact=True)).to_be_disabled()
            shot("ai-key-missing.png")
            page.unroute(async_url)

            def disabled(route):
                response = route.fetch()
                payload = response.json()
                payload.update(
                    enabled=False, availability="disabled", message="AI đang tắt.", latest=None
                )
                route.fulfill(response=response, json=payload)

            page.route(async_url, disabled)
            page.goto(settings.origin + "/ai-analysis?job=" + job + "&new=1")
            expect(page.locator("#data-area")).to_contain_text("AI đang tắt")
            expect(page.get_by_role("button", name="Gửi phân tích", exact=True)).to_be_disabled()
            shot("ai-disabled.png")
            page.unroute(async_url)
            assert not errors, errors
        finally:
            browser.close()
