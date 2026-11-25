"""Server HTTP loopback thật + SQLite thật; CLI giả để cô lập kiểm tra vận chuyển."""

import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest
from conftest import PASSWORD

from app.security import create_admin


@pytest.mark.live_http
def test_localhost_http_auth_and_restart(settings, database, tmp_path):
    create_admin(database, "admin", PASSWORD, PASSWORD)
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    origin = f"http://127.0.0.1:{port}"
    fake_cli = tmp_path / "fake-read.sh"
    fake_cli.write_text("printf '[]'\n")
    live_settings = settings.model_copy(update={"origin": origin, "cli_path": fake_cli})
    path = tmp_path / "server-settings.json"
    path.write_text(live_settings.model_dump_json())
    env = {
        **os.environ,
        "PYTHONPATH": str(Path(__file__).resolve().parents[1]),
        "BACKUPWEB_SETTINGS": str(path),
    }

    def start_server():
        process = subprocess.Popen(
            [sys.executable, "-m", "app.manage", "serve"],
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        for _ in range(200):
            if process.poll() is not None:
                raise AssertionError("Server exited before health check")
            try:
                response = httpx.get(origin + "/healthz", timeout=0.2, trust_env=False)
                if response.status_code == 200:
                    return process
            except httpx.TransportError:
                pass
            time.sleep(0.02)
        process.terminate()
        process.wait(timeout=5)
        raise AssertionError("Server did not become ready")

    process = start_server()
    try:
        with httpx.Client(base_url=origin, timeout=5, trust_env=False) as client:
            assert client.get("/healthz").json() == {"status": "ok"}
            assert client.get("/api/snapshots").status_code == 401
            csrf = client.get("/api/auth/csrf").json()["csrf_token"]
            response = client.post(
                "/api/auth/login",
                json={"username": "admin", "password": PASSWORD},
                headers={"Origin": origin, "X-CSRF-Token": csrf},
            )
            assert response.status_code == 200
            assert client.get("/api/snapshots").json()["data"]["items"] == []
            process.terminate()
            process.wait(timeout=5)
            process = start_server()
            assert client.get("/api/auth/session").status_code == 200
            csrf = client.get("/api/auth/session").json()["csrf_token"]
            assert (
                client.post(
                    "/api/auth/logout",
                    headers={
                        "Origin": origin,
                        "X-CSRF-Token": csrf,
                    },
                ).status_code
                == 200
            )
            assert client.get("/api/snapshots").status_code == 401
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait(timeout=5)
