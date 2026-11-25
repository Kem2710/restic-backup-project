"""Đợt 5: DB/Restic thật trong /tmp; systemd control có fixture riêng."""

import fcntl
import hashlib
import json
import os
import uuid
from pathlib import Path

import pytest
from conftest import ORIGIN, login
from fastapi.testclient import TestClient
from test_jobs import advertised, headers, real_demo, until, worker_process  # noqa: F401

from app.main import create_app
from app.models import ManagementJob
from app.services.jobs import configuration


@pytest.fixture
def admin_demo(real_demo):  # noqa: F811
    settings, database, cli, source, password = real_demo
    selected = settings.model_copy(
        update={
            "allow_policy_changes": True,
            "allow_schedule_control": True,
            "allow_maintenance_jobs": True,
        }
    )
    with TestClient(create_app(selected), base_url=ORIGIN) as client:
        login(client)
        yield selected, database, cli, source, client


def terminal(database, identifier):
    with database.sessions() as session:
        job = session.get(ManagementJob, identifier)
        return job if job and job.state not in {"queued", "running"} else None


def submit(client, path, data, key=None):
    return client.post(path, json=data, headers=headers(client, key))


def wait_job(database, response):
    assert response.status_code == 202, response.text
    job = until(lambda: terminal(database, response.json()["id"]), seconds=25)
    assert job.state == "succeeded", (
        job.state,
        job.error_code,
        job.cli_exit_code,
        job.summary_json,
    )
    return job


def test_new_permissions_auth_csrf_allowlist_and_validation(client, settings):
    params = {"confirmation_fingerprint": "a" * 64, "mode": "metadata"}
    assert client.post("/api/jobs/check", json=params).status_code == 401
    assert client.get("/api/policy").status_code == 401
    login(client)
    assert submit(client, "/api/jobs/check", params).status_code == 403
    assert client.post("/api/jobs/check", json=params).status_code == 403
    assert (
        client.post(
            "/api/jobs/check",
            json=params,
            headers={**headers(client), "Origin": "http://evil.test"},
        ).status_code
        == 403
    )
    assert (
        submit(client, "/api/jobs/check", {**params, "flags": ["--read-data"]}).status_code == 422
    )
    policy = {
        "confirmation_fingerprint": "a" * 64,
        "max_backup_age_hours": 48,
        "keep_last": 1,
        "keep_daily": 0,
        "keep_weekly": 0,
        "keep_monthly": 0,
    }
    assert submit(client, "/api/policy", policy).status_code == 403
    for changes in (
        {"max_backup_age_hours": 0},
        {"keep_last": -1},
        {"keep_last": 0},
        {"max_backup_age_hours": True},
        {"sources": ["/tmp/arbitrary"]},
    ):
        assert submit(client, "/api/policy", {**policy, **changes}).status_code == 422
    assert (
        not settings.allow_policy_changes
        and not settings.allow_schedule_control
        and not settings.allow_maintenance_jobs
    )


@pytest.mark.integration
def test_policy_preview_apply_cli_status_and_audit(admin_demo):
    settings, database, cli, source, client = admin_demo
    before = client.get("/api/policy")
    assert before.status_code == 200, before.text
    assert "password_file" not in before.text and "synthetic-restic" not in before.text
    payload = {
        **before.json()["policy"],
        "max_backup_age_hours": 7,
        "keep_last": 1,
        "keep_daily": 0,
        "keep_weekly": 0,
        "keep_monthly": 0,
        "confirmation_fingerprint": before.json()["fingerprint"],
    }
    original = settings.backup_config.read_bytes()
    preview = submit(client, "/api/policy/preview", payload)
    assert preview.status_code == 200 and preview.json()["after"]["max_backup_age_hours"] == 7
    assert original == settings.backup_config.read_bytes()
    key = str(uuid.uuid4())
    with worker_process(settings, database):
        response = submit(client, "/api/policy", payload, key)
        job = wait_job(database, response)
        updated = client.get("/api/policy").json()
        assert updated["policy"]["max_backup_age_hours"] == 7
        assert json.loads(cli("config", "show", "--json").stdout)["max_backup_age_hours"] == 7
        assert client.get("/api/status").json()["data"]["freshness"]["max_backup_age_hours"] == 7
        assert submit(client, "/api/policy", payload, key).json()["id"] == job.id
        stale = submit(client, "/api/policy", payload)
        assert stale.status_code == 409
    assert json.loads(job.before_json)["max_backup_age_hours"] == 48
    assert json.loads(job.after_json)["max_backup_age_hours"] == 7
    events = [
        json.loads(line)
        for line in (settings.backup_state / "events.jsonl").read_text().splitlines()
    ]
    ends = [e for e in events if e.get("correlation_id") == job.id and e["phase"] == "end"]
    assert (
        len(ends) == 1 and ends[0]["action"] == "policy_update" and ends[0]["result"] == "success"
    )
    assert settings.backup_config.stat().st_mode & 0o777 == 0o600
    assert json.loads(cli("snapshots", "--json").stdout) == []


@pytest.mark.integration
@pytest.mark.parametrize("mode", ["metadata", "read_data"])
def test_check_real_does_not_backup_or_refresh(admin_demo, mode):
    settings, database, cli, source, client = admin_demo
    cli("backup")
    snapshots = json.loads(cli("snapshots", "--json").stdout)
    full = client.get("/api/status").json()["data"]["last_full_backup"]
    with worker_process(settings, database):
        payload = {"confirmation_fingerprint": configuration(settings)["fingerprint"], "mode": mode}
        response = submit(client, "/api/jobs/check", payload)
        job = wait_job(database, response)
        assert (
            job.operation == ("check" if mode == "metadata" else "check_read_data")
            and job.cli_exit_code == 0
        )
        assert json.loads(job.summary_json)["mode"] == mode
        assert client.get("/api/jobs/" + job.id).json()["snapshot_id"] is None
    assert json.loads(cli("snapshots", "--json").stdout) == snapshots
    assert client.get("/api/status").json()["data"]["last_full_backup"] == full


@pytest.mark.integration
def test_retention_preview_real_dry_run_and_paged_evidence(admin_demo):
    settings, database, cli, source, client = admin_demo
    cli(
        "configure",
        "--keep-last",
        "1",
        "--keep-daily",
        "0",
        "--keep-weekly",
        "0",
        "--keep-monthly",
        "0",
    )
    cli("backup")
    (source / "report.txt").write_text("Phiên bản hai\n")
    cli("backup")
    before = json.loads(cli("snapshots", "--json").stdout)
    with worker_process(settings, database):
        response = submit(
            client,
            "/api/jobs/retention-preview",
            {"confirmation_fingerprint": configuration(settings)["fingerprint"]},
        )
        job = wait_job(database, response)
        data = client.get(f"/api/jobs/{job.id}/retention-preview?limit=1").json()
        assert data["preview_only"] and data["total"] == 2 and data["has_more"]
        assert data["summary"]["keep"] == 1 and data["summary"]["remove"] == 1
        rows = json.loads(job.result_json)
        assert {r["id"] for r in rows} == {s["id"] for s in before}
        assert {r["decision"] for r in rows} == {"keep", "remove"}
        assert data["fingerprint"] == job.fingerprint
    assert json.loads(cli("snapshots", "--json").stdout) == before


@pytest.mark.integration
def test_pending_running_and_interrupted_block_policy(admin_demo):
    settings, database, cli, source, client = admin_demo
    before = client.get("/api/policy").json()
    payload = {
        **before["policy"],
        "max_backup_age_hours": 8,
        "confirmation_fingerprint": before["fingerprint"],
    }
    original = settings.backup_config.read_bytes()
    with advertised(database, settings):
        first = submit(
            client,
            "/api/jobs/check",
            {"confirmation_fingerprint": before["fingerprint"], "mode": "metadata"},
        )
        assert first.status_code == 202
        for state in ("queued", "running", "interrupted"):
            with database.sessions.begin() as session:
                session.get(ManagementJob, first.json()["id"]).state = state
            response = submit(client, "/api/policy", payload)
            assert response.status_code == 409
    assert settings.backup_config.read_bytes() == original


@pytest.mark.integration
def test_cli_shared_configuration_lock_blocks_policy(admin_demo):
    settings, database, cli, source, client = admin_demo
    before = client.get("/api/policy").json()
    payload = {
        **before["policy"],
        "max_backup_age_hours": 8,
        "confirmation_fingerprint": before["fingerprint"],
    }
    with advertised(database, settings):
        queued = submit(client, "/api/policy", payload)
        assert queued.status_code == 202
    lock = Path(f"/tmp/backupctl-locks-{os.getuid()}") / (
        "config-" + hashlib.sha256(str(settings.backup_config).encode()).hexdigest() + ".lock"
    )
    fd = os.open(lock, os.O_RDWR)
    original = settings.backup_config.read_bytes()
    try:
        # Cùng khóa thật CLI backup/restore/check giữ suốt tác vụ.
        fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        with worker_process(settings, database):
            job = until(lambda: terminal(database, queued.json()["id"]))
            assert (
                job.state == "failed"
                and job.cli_exit_code == 75
                and job.error_code == "configuration_busy"
            )
    finally:
        os.close(fd)
    assert settings.backup_config.read_bytes() == original


def test_schema4_migration_keeps_auth_jobs_and_ddl(settings):
    from sqlalchemy import inspect, text

    from app.database import Database
    from app.migrations import migrate, ready
    from app.models import (
        Admin,
        BackupJob,
        LoginLimit,
        LoginSession,
        RestoreJob,
        SchemaMigration,
        WorkerState,
    )
    from app.security import create_admin

    database = Database(settings)
    for model in (
        Admin,
        LoginSession,
        LoginLimit,
        SchemaMigration,
        WorkerState,
        BackupJob,
        RestoreJob,
    ):
        model.__table__.create(database.engine)
    create_admin(database, "old-admin", "synthetic-password-stage4", "synthetic-password-stage4")
    common = dict(
        requester="old-admin",
        created_at=123,
        state="succeeded",
        config_file="/demo/config",
        repository="/demo/repo",
        scope_key="d" * 64,
        fingerprint="e" * 64,
    )
    with database.sessions.begin() as session:
        session.add(SchemaMigration(version=4, applied_at=123))
        session.add(WorkerState(id=1, revision=7, phase="stopped"))
        session.add(LoginSession(token_hash="b" * 64, admin_id=1, expires_at=9999999999))
        session.add(LoginLimit(id=1, attempts=4, window_end=9999999999))
        session.add(
            BackupJob(
                id="a" * 36,
                operation="backup",
                idempotency_key="c" * 36,
                correlation_id="f" * 36,
                snapshot_id="1" * 64,
                **common,
            )
        )
        session.add(
            RestoreJob(
                id="b" * 36,
                operation="restore",
                idempotency_key="g" * 36,
                correlation_id="h" * 36,
                snapshot_id="2" * 64,
                restore_mode="all",
                target_path="/demo/restore/old",
                restore_root="/demo/restore",
                request_digest="3" * 64,
                **common,
            )
        )
    tables = (
        "admin",
        "login_sessions",
        "login_limit",
        "backup_jobs",
        "restore_jobs",
        "worker_state",
    )

    def snapshot():
        with database.engine.connect() as connection:
            return [
                (
                    connection.execute(text(f"SELECT * FROM {table}")).fetchall(),
                    connection.execute(
                        text("SELECT sql FROM sqlite_master WHERE name=:name"), {"name": table}
                    ).scalar(),
                )
                for table in tables
            ]

    before = snapshot()
    assert not ready(database)
    migrate(database)
    migrate(database)
    assert ready(database) and snapshot() == before
    assert "management_jobs" in inspect(database.engine).get_table_names()
    database.close()


@pytest.mark.integration
def test_concurrent_updates_idempotency_and_external_config_lock(admin_demo):
    from concurrent.futures import ThreadPoolExecutor

    from app.services import management

    settings, database, cli, source, client = admin_demo
    before = client.get("/api/policy").json()
    parameters = {
        **before["policy"],
        "max_backup_age_hours": 9,
        "confirmation_fingerprint": before["fingerprint"],
    }
    lock = Path(f"/tmp/backupctl-locks-{os.getuid()}") / (
        "config-" + hashlib.sha256(str(settings.backup_config).encode()).hexdigest() + ".lock"
    )
    fd = os.open(lock, os.O_RDWR)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with advertised(database, settings):
            blocked = submit(client, "/api/policy", parameters)
            assert blocked.status_code == 409
            assert blocked.json()["detail"]["code"] == "configuration_busy"
    finally:
        os.close(fd)
    key = str(uuid.uuid4())
    with advertised(database, settings), ThreadPoolExecutor(max_workers=3) as pool:
        futures = [
            pool.submit(
                management.enqueue, database, settings, "admin", key, "policy_update", parameters
            )
            for _ in range(3)
        ]
        assert len({future.result()["id"] for future in futures}) == 1
        with pytest.raises(Exception) as failure:
            management.enqueue(
                database, settings, "admin", str(uuid.uuid4()), "policy_update", parameters
            )
        assert failure.value.status_code == 409
    assert settings.backup_config.read_bytes()
    assert json.loads(settings.backup_config.read_text())["max_backup_age_hours"] == 48


@pytest.mark.integration
@pytest.mark.parametrize("action", ["timeout", "crash"])
def test_maintenance_owned_process_timeout_crash_never_retries(admin_demo, action):
    import subprocess

    from test_jobs import fake_restic, process_is_live

    from app.services.jobs import capabilities, lease_held

    settings, database, cli, source, client = admin_demo
    settings, marker = fake_restic(settings, source, "slow")
    if action == "timeout":
        settings = settings.model_copy(update={"maintenance_timeout_seconds": 1})
    unrelated = subprocess.Popen(["/usr/bin/sleep", "120"])
    try:
        with worker_process(settings, database) as worker:
            response = submit(
                client,
                "/api/jobs/check",
                {
                    "confirmation_fingerprint": configuration(settings)["fingerprint"],
                    "mode": "read_data",
                },
            )
            assert response.status_code == 202
            until(lambda: marker.exists() and process_is_live(marker))
            if action == "crash":
                worker.kill()
                worker.wait(8)
            else:
                result = until(lambda: terminal(database, response.json()["id"]))
                assert result.state == "interrupted" and result.error_code == "write_timeout"
            until(lambda: not process_is_live(marker))
            assert unrelated.poll() is None
        until(lambda: not lease_held(settings))
        with worker_process(settings, database):
            result = until(lambda: terminal(database, response.json()["id"]))
            assert result.state == "interrupted" and result.reviewed_at is None
            until(lambda: capabilities(database, settings)["blocked"])
        starts = [
            json.loads(line)
            for line in (settings.backup_state / "events.jsonl").read_text().splitlines()
        ]
        assert (
            sum(e.get("correlation_id") == result.id and e["phase"] == "start" for e in starts) == 1
        )
        assert json.loads(cli("snapshots", "--json").stdout) == []
    finally:
        unrelated.terminate()
        unrelated.wait(5)


def test_management_collector_bounds_redacts_and_requires_proof():
    from types import SimpleNamespace

    from app.services.management_results import safe_result, verified
    from app.worker import OutputCollector

    collector = OutputCollector(1024, "retention_preview", result_limit=1024)
    for index in range(50):
        collector.feed(
            "stdout",
            (
                json.dumps(
                    {
                        "message_type": "retention_item",
                        "group": 0,
                        "hostname": "demo",
                        "paths": ["/tmp/data"],
                        "id": f"{index:064x}",
                        "time": "2026-11-24T00:00:00Z",
                        "decision": "keep",
                    }
                )
                + "\n"
            ).encode(),
        )
    collector.feed("stderr", b"password=synthetic-secret\n")
    assert collector.result_truncated and len(collector.result_items) < 50
    assert "synthetic-secret" not in json.dumps(collector.diagnostics())
    assert safe_result({"operation": "check", "raw_settings": {"secret": "hidden"}}) is None
    job = SimpleNamespace(
        operation="check", request_digest="a" * 64, request_json='{"mode":"metadata"}'
    )
    assert not verified(job, None, 0, None)
    assert not verified(
        job,
        {"operation": "check", "request_digest": "b" * 64, "cli_exit_code": 0, "completed": True},
        0,
        None,
    )


@pytest.mark.integration
@pytest.mark.parametrize("fault", ["save", "audit_end"])
def test_policy_save_error_preserves_file_and_missing_final_audit_requires_review(
    admin_demo, fault
):
    import shlex

    from app.settings import PROJECT_ROOT

    settings, database, cli, source, client = admin_demo
    before = client.get("/api/policy").json()
    parameters = {
        **before["policy"],
        "max_backup_age_hours": 9,
        "confirmation_fingerprint": before["fingerprint"],
    }
    root = source.parent / "policy-faults"
    root.mkdir()
    executable = root / ("mv" if fault == "save" else "jq")
    executable.write_text(
        "#!/usr/bin/python3\nimport os,sys\n"
        + (
            "raise SystemExit(73)\n"
            if fault == "save"
            else "args=sys.argv[1:]\n"
            "if any(args[i:i+3]==['--arg','phase','end'] for i in range(len(args))):\n"
            "    raise SystemExit(73)\n"
            "os.execv('/usr/bin/jq',['/usr/bin/jq',*args])\n"
        )
    )
    executable.chmod(0o700)
    wrapper = root / "cli.sh"
    wrapper.write_text(
        "#!/usr/bin/bash\nexport PATH="
        + shlex.quote(str(root) + ":/usr/local/bin:/usr/bin:/bin")
        + "\nexec /usr/bin/bash "
        + shlex.quote(str(PROJECT_ROOT / "backupctl.sh"))
        + ' "$@"\n'
    )
    wrapper.chmod(0o700)
    selected = settings.model_copy(update={"cli_path": wrapper})
    original = settings.backup_config.read_bytes()
    with worker_process(selected, database):
        response = submit(client, "/api/policy", parameters)
        assert response.status_code == 202
        job = until(lambda: terminal(database, response.json()["id"]))
        assert job.cli_exit_code == 73
        if fault == "save":
            assert job.state == "failed" and settings.backup_config.read_bytes() == original
        else:
            assert job.state == "interrupted" and job.reviewed_at is None
            assert json.loads(settings.backup_config.read_text())["max_backup_age_hours"] == 9
            assert json.loads(job.after_json)["max_backup_age_hours"] == 9


@pytest.mark.integration
def test_policy_update_while_status_reads_validated_config_snapshot(admin_demo):
    """Truy vấn Tổng quan còn chạy sau điều hướng không giữ khóa ghi chính sách."""
    import subprocess
    import sys

    from app.services.cli_adapter import CliAdapter, Operation

    settings, database, cli, source, client = admin_demo
    policy = client.get("/api/policy").json()
    marker = source.parent / "status-snapshots-started"
    release = source.parent / "release-status-query"
    executable = source.parent / "gated-restic"
    executable.write_text(
        f"#!{sys.executable}\nimport os,sys,time\nfrom pathlib import Path\n"
        + f"marker=Path({str(marker)!r});release=Path({str(release)!r})\n"
        + "if 'snapshots' in sys.argv[1:]:\n"
        + "    marker.touch()\n"
        + "    while not release.exists():time.sleep(0.02)\n"
        + "os.execv('/usr/bin/restic',['/usr/bin/restic',*sys.argv[1:]])\n"
    )
    executable.chmod(0o700)
    read_settings = settings.model_copy(update={"restic_path": executable})
    adapter = CliAdapter(read_settings)
    process = subprocess.Popen(
        adapter.command(Operation.STATUS),
        env=adapter.environment(),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    original = settings.backup_config.read_bytes()
    try:
        until(marker.exists)
        with worker_process(settings, database):
            wait_job(
                database,
                submit(
                    client,
                    "/api/policy",
                    {
                        **policy["policy"],
                        "max_backup_age_hours": 9,
                        "confirmation_fingerprint": policy["fingerprint"],
                    },
                ),
            )
        assert process.poll() is None, "Phép thử phải giữ truy vấn status còn chạy khi ghi"
        assert original != settings.backup_config.read_bytes()
        release.touch()
        output, _ = process.communicate(timeout=15)
        assert process.returncode in (0, 70)
        assert json.loads(output)["freshness"]["max_backup_age_hours"] == 48
        assert client.get("/api/status").json()["data"]["freshness"]["max_backup_age_hours"] == 9
    finally:
        release.touch()
        if process.poll() is None:
            process.communicate(timeout=15)
