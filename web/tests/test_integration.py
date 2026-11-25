"""Tích hợp Bash + Restic thật; API chỉ đọc, setup ghi dữ liệu giả riêng."""

import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
from conftest import ORIGIN, PASSWORD, login
from fastapi.testclient import TestClient

from app.database import Database
from app.main import create_app
from app.security import create_admin
from app.settings import PROJECT_ROOT, Settings


@pytest.mark.integration
def test_read_apis_real_restic_do_not_mutate(tmp_path):
    if not shutil.which("restic"):
        pytest.skip("Chưa cài Restic; không giả lập bài tích hợp kho.")
    source = tmp_path / "source with spaces"
    source.mkdir()
    (source / "report.txt").write_text("synthetic personal-data-free fixture")
    secure = tmp_path / "secure"
    secure.mkdir(mode=0o700)
    (secure / "password").write_text("synthetic-restic-password-only\n")
    (secure / "password").chmod(0o600)
    settings = Settings(
        backup_config=tmp_path / "config.json",
        backup_state=tmp_path / "state/backupctl",
        runtime_dir=tmp_path / "web-runtime",
        account_home=tmp_path / "account",
        restic_path=Path(shutil.which("restic")),
        cli_timeout_seconds=60,
    )
    env = {
        **os.environ,
        "XDG_STATE_HOME": str(settings.backup_state.parent),
        "XDG_CONFIG_HOME": str(tmp_path / "xdg-config"),
    }

    def cli(*args):
        return subprocess.run(
            [
                "/usr/bin/bash",
                str(PROJECT_ROOT / "backupctl.sh"),
                "--config",
                str(settings.backup_config),
                *args,
            ],
            env=env,
            capture_output=True,
            text=True,
            check=True,
            timeout=60,
        ).stdout

    cli(
        "configure",
        "--source",
        str(source),
        "--repository",
        str(tmp_path / "repository"),
        "--password-file",
        str(secure / "password"),
        "--restore-dir",
        str(tmp_path / "restores"),
    )
    cli("init")
    cli("backup")
    snapshot_before = json.loads(cli("snapshots", "--json"))
    log = settings.backup_state / "events.jsonl"
    config_hash = hashlib.sha256(settings.backup_config.read_bytes()).digest()
    log_hash = hashlib.sha256(log.read_bytes()).digest()
    repo_config_hash = hashlib.sha256((tmp_path / "repository/config").read_bytes()).digest()
    db = Database(settings)
    db.initialize()
    create_admin(db, "admin", PASSWORD, PASSWORD)
    db.close()
    with TestClient(create_app(settings), base_url=ORIGIN) as client:
        assert login(client).status_code == 200
        for _ in range(2):
            status = client.get("/api/status")
            assert status.status_code in {200, 207}
            assert status.json()["data"]["freshness"]["state"] == "fresh"
            assert (
                status.json()["data"]["latest_matching_snapshot"]["id"] == snapshot_before[-1]["id"]
            )
            r = client.get("/api/snapshots?limit=1")
            assert r.status_code == 200 and len(r.json()["data"]["items"]) == 1
            r = client.get("/api/audit")
            assert r.status_code == 200
            assert any(row["action"] == "backup" for row in r.json()["data"]["items"])
            assert "password_file" not in r.text and "synthetic-restic-password-only" not in r.text
            r = client.get("/api/schedule")
            assert r.status_code in {200, 502}
            if r.status_code == 502:
                assert r.json()["outcome"] == "error" and r.json()["data"] is None
        # Missing sources must still allow the status query; web never validates
        # backup sources itself or replaces Bash rules.
        (source / "report.txt").unlink()
        source.rmdir()
        r = client.get("/api/status")
        assert r.json()["data"]["sources"][0]["readable"] is False
    assert config_hash == hashlib.sha256(settings.backup_config.read_bytes()).digest()
    assert log_hash == hashlib.sha256(log.read_bytes()).digest()
    assert (
        repo_config_hash == hashlib.sha256((tmp_path / "repository/config").read_bytes()).digest()
    )
    assert snapshot_before == json.loads(cli("snapshots", "--json"))
    assert log_hash == hashlib.sha256(log.read_bytes()).digest()
