"""Bằng chứng từ Restic thật; AI provider luôn giả, chỉ kho/runtime /tmp."""

import hashlib
import json
from pathlib import Path

import pytest
from conftest import ORIGIN, login
from fastapi.testclient import TestClient
from test_ai import KEY, FakeProvider, preview, send
from test_jobs import real_demo, submit, terminal_job, until, worker_process  # noqa: F401
from test_restore import finish_restore

from app.main import create_app
from app.services.jobs import configuration


@pytest.mark.integration
def test_real_incomplete_signal_and_ai_error_independent_backup_restore(real_demo):  # noqa: F811
    settings, db, cli, source, _ = real_demo
    key = source.parent / "gemini-test.key"
    key.write_text(KEY)
    key.chmod(0o600)
    settings = settings.model_copy(
        update={
            "allow_ai_analysis": True,
            "allow_restore_jobs": True,
            "ai_key_file": key,
            "ai_model": "test-fixture-model",
        }
    )
    blocked = source / "unreadable.txt"
    blocked.write_text("Dữ liệu kiểm thử quyền đọc\n")
    blocked.chmod(0)
    with TestClient(create_app(settings), base_url=ORIGIN) as client:
        fake = FakeProvider("network")
        client.app.state.ai_provider = fake
        login(client)
        with worker_process(settings, db):
            try:
                first = submit(db, settings)
                failed = until(lambda: terminal_job(db, first["id"]))
                assert failed.state == "incomplete" and failed.cli_exit_code == 3
                assert json.loads(failed.diagnostics_json).get("signals") == [
                    "source_permission_denied"
                ]
            finally:
                blocked.chmod(0o600)
            evidence = preview(client, failed.id)
            assert evidence["sufficient_evidence"]
            ai = send(client, failed.id).json()
            assert ai["state"] == "failed" and ai["error_code"] == "network"
            before = (source / "report.txt").read_bytes()
            second = submit(db, settings)
            success = until(lambda: terminal_job(db, second["id"]))
            assert success.state == "succeeded"
            restored = finish_restore(client, settings, db, success.snapshot_id)
            target = Path(restored["target_path"]) / str(source / "report.txt").lstrip("/")
            assert hashlib.sha256(target.read_bytes()).digest() == hashlib.sha256(before).digest()
            assert client.get("/api/jobs/" + failed.id).json()["state"] == "incomplete"
            assert configuration(settings)["fingerprint"] == success.fingerprint
