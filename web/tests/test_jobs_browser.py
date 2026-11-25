"""Nghiệm thu Chrome + HTTP + worker + Restic thật, chỉ kho /tmp riêng."""

import json
import os
import socket
import subprocess
import sys
from contextlib import contextmanager
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from playwright.sync_api import expect, sync_playwright
from test_jobs import real_demo, until, worker_process  # noqa: F401

from app.settings import PROJECT_ROOT


@contextmanager
def web_server(settings):
    filename = settings.runtime_dir / "browser-job-settings.json"
    filename.write_text(settings.model_dump_json())
    filename.chmod(0o600)
    process = subprocess.Popen(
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

        def healthy():
            assert process.poll() is None
            try:
                return (
                    httpx.get(
                        settings.origin + "/healthz", trust_env=False, timeout=0.2
                    ).status_code
                    == 200
                )
            except httpx.TransportError:
                return False

        until(healthy)
        yield process
    finally:
        process.terminate()
        process.wait(8)


@pytest.mark.browser
def test_real_browser_backup_job_snapshot_and_responsive(real_demo):  # noqa: F811
    settings, database, cli, _, _ = real_demo
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    settings = settings.model_copy(update={"origin": f"http://127.0.0.1:{port}"})
    screenshots = PROJECT_ROOT / "docs/screenshots"
    screenshots.mkdir(exist_ok=True)
    with worker_process(settings, database), web_server(settings), sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome", headless=True)
        context = browser.new_context(
            viewport={"width": 1366, "height": 768}, locale="vi-VN", timezone_id="Asia/Ho_Chi_Minh"
        )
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
        page.wait_for_url(settings.origin + "/dashboard")
        expect(page.locator("#backup-button")).to_be_enabled()
        expect(page.locator(".sidebar-bottom")).to_contain_text("Cho phép sao lưu")
        page.locator("#backup-button").click()
        expect(page.locator("#detail-dialog")).to_be_visible()
        config = json.loads(settings.backup_config.read_text())
        expect(page.locator("#detail-body")).to_contain_text(config["repository"])
        expect(page.locator("#detail-body")).to_contain_text(config["sources"][0])
        page.evaluate("document.fonts.ready")
        page.screenshot(path=str(screenshots / "backup-confirmation.png"), full_page=True)
        with page.expect_response("**/api/jobs/backup") as response:
            page.locator(".confirm-backup").click()
        assert response.value.status == 202
        page.wait_for_url("**/jobs?job=*")
        identifier = parse_qs(urlsplit(page.url).query)["job"][0]
        expect(page.locator("#detail-body")).to_contain_text("Đã hoàn tất", timeout=30000)
        job = page.request.get(settings.origin + "/api/jobs/" + identifier).json()
        assert job["state"] == "succeeded" and job["cli_exit_code"] == 0
        assert job["snapshot_id"]
        expect(page.locator("#detail-body")).to_contain_text(job["snapshot_id"])
        page.screenshot(path=str(screenshots / "job-succeeded.png"), full_page=True)
        page.locator("#close-detail").click()
        expect(page.locator("#data-area")).to_contain_text("Đã hoàn tất")
        page.screenshot(path=str(screenshots / "jobs.png"), full_page=True)
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        page.set_viewport_size({"width": 390, "height": 844})
        expect(page.locator("#sidebar")).to_have_css("transform", "matrix(1, 0, 0, 1, -240, 0)")
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        page.screenshot(path=str(screenshots / "jobs-mobile.png"), full_page=True)
        page.set_viewport_size({"width": 1366, "height": 768})
        page.goto(settings.origin + "/snapshots")
        expect(page.locator("#data-area")).to_contain_text(job["snapshot_id"][:12], timeout=15000)
        page.screenshot(path=str(screenshots / "backup-snapshot.png"), full_page=True)
        page.goto(settings.origin + "/dashboard")
        expect(page.locator("#data-area")).to_contain_text(job["snapshot_id"][:12], timeout=15000)
        expect(page.locator("#data-area")).to_contain_text("Còn mới")
        page.screenshot(path=str(screenshots / "backup-dashboard.png"), full_page=True)
        assert not errors, errors
        browser.close()
    assert job["snapshot_id"] in {
        item["id"] for item in json.loads(cli("snapshots", "--json").stdout)
    }


@pytest.mark.live_http
@pytest.mark.integration
def test_real_http_web_restart_during_worker_backup(real_demo):  # noqa: F811
    from test_jobs import get_job, terminal_job

    settings, database, cli, source, _ = real_demo
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    marker = source.parent / "actual-http-backup-started"
    restic = source.parent / "delayed-real-restic"
    restic.write_text(f"""#!{sys.executable}
import os,sys,time
if sys.argv[1:]==['version']:
    os.execv('/usr/bin/restic',['/usr/bin/restic',*sys.argv[1:]])
open({str(marker)!r},'w').close()
time.sleep(4)
os.execv('/usr/bin/restic',['/usr/bin/restic',*sys.argv[1:]])
""")
    restic.chmod(0o700)
    settings = settings.model_copy(
        update={
            "origin": f"http://127.0.0.1:{port}",
            "restic_path": restic,
            "cli_timeout_seconds": 0.1,
        }
    )
    with (
        worker_process(settings, database) as worker,
        httpx.Client(base_url=settings.origin, trust_env=False, timeout=3) as client,
    ):
        with web_server(settings):
            csrf = client.get("/api/auth/csrf").json()["csrf_token"]
            login = client.post(
                "/api/auth/login",
                json={"username": "admin", "password": "synthetic-password-only"},
                headers={"Origin": settings.origin, "X-CSRF-Token": csrf},
            )
            assert login.status_code == 200
            cap = client.get("/api/jobs/capabilities").json()
            import uuid

            response = client.post(
                "/api/jobs/backup",
                json={"confirmation_fingerprint": cap["scope"]["fingerprint"]},
                headers={
                    "Origin": settings.origin,
                    "X-CSRF-Token": login.json()["csrf_token"],
                    "Idempotency-Key": str(uuid.uuid4()),
                },
            )
            assert response.status_code == 202
            identifier = response.json()["id"]
            until(marker.exists)
            assert get_job(database, identifier).state == "running"
        assert worker.poll() is None
        with web_server(settings):
            # Cookie/phiên trong DB cũ vẫn hợp lệ; không login hoặc tạo admin lại.
            assert client.get("/api/jobs/" + identifier).status_code == 200
            job = until(lambda: terminal_job(database, identifier))
            assert job.state == "succeeded" and worker.poll() is None
    assert job.snapshot_id in {item["id"] for item in json.loads(cli("snapshots", "--json").stdout)}
