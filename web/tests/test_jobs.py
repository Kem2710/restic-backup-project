"""Đợt 3: SQLite thật, fake CLI có phân biệt và backup Restic thật trên /tmp."""

import concurrent.futures
import hashlib
import json
import os
import signal
import sqlite3
import subprocess
import sys
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

import pytest
from conftest import ORIGIN, PASSWORD, login
from fastapi.testclient import TestClient
from sqlalchemy import update

from app.backup_database import backup_database
from app.database import Database
from app.main import create_app
from app.migrations import migrate, ready
from app.models import Admin, BackupJob, LoginLimit, LoginSession, WorkerState
from app.security import create_admin
from app.services.jobs import capabilities, configuration, enqueue, exclusive_worker, lease_held
from app.settings import PROJECT_ROOT
from app.worker import OutputCollector, Worker, review_job


def until(function, seconds=15):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        result = function()
        if result:
            return result
        time.sleep(0.04)
    raise AssertionError("Quá hạn chờ điều kiện kiểm thử")


@pytest.fixture
def enabled(settings, tmp_path):
    settings.backup_config.write_text(
        json.dumps(
            {
                "repository": str(tmp_path / "repository"),
                "sources": [str(tmp_path / "source")],
                "password_file": str(tmp_path / "private/password"),
            }
        )
    )
    return settings.model_copy(update={"allow_backup_jobs": True})


@contextmanager
def advertised(database, settings):
    with exclusive_worker(settings):
        with database.sessions.begin() as session:
            state = session.get(WorkerState, 1)
            state.phase = "idle"
            state.worker_id = str(uuid.uuid4())
            state.heartbeat = int(time.time())
        yield


def headers(client, key=None):
    return {
        "Origin": ORIGIN,
        "X-CSRF-Token": client.get("/api/auth/session").json()["csrf_token"],
        "Idempotency-Key": key or str(uuid.uuid4()),
    }


def payload(settings):
    return {"confirmation_fingerprint": configuration(settings)["fingerprint"]}


def test_stage2_migration_and_consistent_backup_preserve_auth(settings, tmp_path):
    db = Database(settings)
    for table in (Admin.__table__, LoginSession.__table__, LoginLimit.__table__):
        table.create(db.engine)
    create_admin(db, "admin", PASSWORD, PASSWORD)
    with db.sessions.begin() as session:
        session.add(LoginSession(token_hash="a" * 64, admin_id=1, expires_at=9999999999))
        session.add(LoginLimit(id=1, attempts=4, window_end=9999999999))

    def snapshot():
        with sqlite3.connect(settings.database_path) as conn:
            return [
                conn.execute(f"SELECT * FROM {table}").fetchall()
                for table in ("admin", "login_sessions", "login_limit")
            ]

    before = snapshot()
    assert not ready(db)
    copy = tmp_path / "stage2-consistent.sqlite3"
    backup_database(settings, copy)
    assert copy.stat().st_mode & 0o777 == 0o600
    with sqlite3.connect(copy) as conn:
        assert conn.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert conn.execute("SELECT attempts FROM login_limit").fetchone() == (4,)
    with pytest.raises(FileExistsError):
        backup_database(settings, copy)
    migrate(db)
    migrate(db)
    assert ready(db) and snapshot() == before
    db.close()


def test_job_routes_auth_csrf_read_only_and_input(client, enabled, database):
    assert client.get("/api/jobs").status_code == 401
    assert client.get("/api/jobs/no-such-job").status_code == 401
    assert client.post("/api/jobs/backup", json=payload(enabled)).status_code == 401
    assert client.get("/jobs", follow_redirects=False).status_code == 303
    login(client)
    assert client.post("/api/jobs/backup", json=payload(enabled)).status_code == 403
    protected = headers(client)
    assert (
        client.post("/api/jobs/backup", json=payload(enabled), headers=protected).status_code == 403
    )
    client.app.state.settings = enabled
    with advertised(database, enabled):
        assert (
            client.post(
                "/api/jobs/backup",
                json=payload(enabled),
                headers={**protected, "Origin": "http://evil.test"},
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/api/jobs/backup", json={**payload(enabled), "command": "sh"}, headers=protected
            ).status_code
            == 422
        )
        assert (
            client.post(
                "/api/jobs/backup",
                json=payload(enabled),
                headers={**protected, "Idempotency-Key": "x" * 36},
            ).status_code
            == 422
        )
    assert client.get("/api/jobs?limit=0").status_code == 422
    assert client.get("/api/jobs?arbitrary=1").status_code == 422
    assert client.get("/api/jobs/no-such-job").status_code == 404
    assert client.get("/api/jobs").json()["items"] == []


def test_worker_offline_stale_and_configuration_confirmation(client, enabled, database):
    login(client)
    client.app.state.settings = enabled
    assert (
        client.post("/api/jobs/backup", json=payload(enabled), headers=headers(client)).status_code
        == 503
    )
    with advertised(database, enabled):
        with database.sessions.begin() as session:
            session.execute(update(WorkerState).values(heartbeat=int(time.time()) - 60))
        cap = client.get("/api/jobs/capabilities").json()
        assert cap["worker"]["state"] == "stale" and not cap["worker"]["ready"]
        assert (
            client.post(
                "/api/jobs/backup", json=payload(enabled), headers=headers(client)
            ).status_code
            == 503
        )
    with advertised(database, enabled):
        old = payload(enabled)
        enabled.backup_config.write_text(enabled.backup_config.read_text() + "\n")
        response = client.post("/api/jobs/backup", json=old, headers=headers(client))
        assert (
            response.status_code == 409
            and response.json()["detail"]["code"] == "configuration_changed"
        )


def test_concurrent_idempotency_and_active_scope(client, enabled, database):
    login(client)
    client.app.state.settings = enabled
    protected, body = headers(client), payload(enabled)
    with advertised(database, enabled):
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            responses = list(
                pool.map(
                    lambda _: client.post("/api/jobs/backup", json=body, headers=protected),
                    range(6),
                )
            )
        assert {r.status_code for r in responses} == {202}
        identifiers = {r.json()["id"] for r in responses}
        assert len(identifiers) == 1
        conflict = client.post("/api/jobs/backup", json=body, headers=headers(client))
        assert conflict.status_code == 409 and conflict.json()["detail"]["job_id"] in identifiers
    # Gửi lại khi offline vẫn nhận đúng job bền vững cũ.
    assert client.post("/api/jobs/backup", json=body, headers=protected).status_code == 202
    assert client.get("/api/jobs?limit=1").json()["total"] == 1
    output = client.get("/api/jobs/" + next(iter(identifiers))).text
    assert "password_file" not in output and "idempotency_key" not in output


def test_output_collector_bounded_summary_and_secrets():
    collector = OutputCollector(1024)
    secret = b"password=synthetic-secret token=synthetic-token RESTIC_PASSWORD=hidden"
    for _ in range(2000):
        collector.feed("stdout", secret + b"x" * 1000)
        collector.feed("stderr", secret + b"\n")
        assert len(collector.line) <= 65536
    collector.feed(
        "stdout",
        b"\n"
        + json.dumps(
            {
                "message_type": "summary",
                "snapshot_id": "a" * 64,
                "total_files_processed": 3,
                "password": "synthetic-secret",
            }
        ).encode()
        + b"\n",
    )
    assert collector.summary == {"snapshot_id": "a" * 64, "total_files_processed": 3}
    assert collector.diagnostics()["output_truncated"]
    assert "synthetic-secret" not in json.dumps(collector.diagnostics())


@pytest.fixture
def real_demo(settings, tmp_path):
    assert os.geteuid() != 0, "Kiểm thử incomplete cần tài khoản thường"
    source = tmp_path / "source with spaces"
    source.mkdir()
    (source / "report.txt").write_text("Dữ liệu giả của kiểm thử hàng đợi\n")
    secure = tmp_path / "secure"
    secure.mkdir(mode=0o700)
    password = secure / "password"
    password.write_text("synthetic-restic-jobs-only\n")
    password.chmod(0o600)
    selected = settings.model_copy(update={"allow_backup_jobs": True})
    env = {
        **os.environ,
        "XDG_STATE_HOME": str(selected.backup_state.parent),
        "XDG_CONFIG_HOME": str(tmp_path / "xdg"),
    }

    def cli(*args, check=True):
        return subprocess.run(
            [
                "/usr/bin/bash",
                str(PROJECT_ROOT / "backupctl.sh"),
                "--config",
                str(selected.backup_config),
                *args,
            ],
            env=env,
            capture_output=True,
            text=True,
            check=check,
            timeout=60,
        )

    cli(
        "configure",
        "--source",
        str(source),
        "--repository",
        str(tmp_path / "repository"),
        "--password-file",
        str(password),
        "--restore-dir",
        str(tmp_path / "restores"),
    )
    cli("init")
    db = Database(selected)
    db.initialize()
    create_admin(db, "admin", PASSWORD, PASSWORD)
    yield selected, db, cli, source, password
    db.close()


@contextmanager
def worker_process(settings, database):
    filename = settings.runtime_dir / "test-worker-settings.json"
    filename.write_text(settings.model_dump_json())
    filename.chmod(0o600)
    process = subprocess.Popen(
        [sys.executable, "-m", "app.manage", "worker"],
        env={
            **os.environ,
            "PYTHONPATH": str(PROJECT_ROOT / "web"),
            "BACKUPWEB_SETTINGS": str(filename),
        },
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:

        def started():
            assert process.poll() is None, "Worker dừng sớm"
            return capabilities(database, settings)["worker"]["state"] in {
                "idle",
                "running",
                "blocked",
            }

        until(started)
        yield process
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(8)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(8)


def submit(database, settings):
    return enqueue(
        database, settings, "admin", str(uuid.uuid4()), configuration(settings)["fingerprint"]
    )


def get_job(database, identifier):
    with database.sessions() as session:
        return session.get(BackupJob, identifier)


def terminal_job(database, identifier):
    job = get_job(database, identifier)
    return job if job.state not in ("queued", "running") else None


@pytest.mark.integration
def test_real_backup_correlates_audit_snapshot_and_web_restart(real_demo):
    settings, database, cli, source, _ = real_demo
    with worker_process(settings, database):
        with TestClient(create_app(settings), base_url=ORIGIN) as web:
            login(web)
            response = web.post("/api/jobs/backup", json=payload(settings), headers=headers(web))
            assert response.status_code == 202
            identifier = response.json()["id"]
        # Server lifespan dừng, worker vẫn xử lý độc lập.
        job = until(lambda: terminal_job(database, identifier))
        assert job.state == "succeeded" and job.cli_exit_code == 0, job.error_code
        assert len(job.snapshot_id) == 64
        snapshots = json.loads(cli("snapshots", "--json").stdout)
        assert job.snapshot_id in {item["id"] for item in snapshots}
        events = [
            json.loads(line)
            for line in (settings.backup_state / "events.jsonl").read_text().splitlines()
        ]
        ends = [e for e in events if e.get("correlation_id") == identifier and e["phase"] == "end"]
        assert len(ends) == 1 and ends[0]["snapshot_id"] == job.snapshot_id
        with TestClient(create_app(settings), base_url=ORIGIN) as web:
            assert login(web).status_code == 200
            assert web.get("/api/jobs/" + identifier).json()["snapshot_id"] == job.snapshot_id
            assert web.get("/api/status").json()["data"]["freshness"]["state"] == "fresh"
            assert web.get("/api/snapshots").status_code == 200
            assert web.get("/api/audit").status_code == 200
    # Singleton thật, không chỉ mô phỏng ở API.


@pytest.mark.integration
def test_two_workers_refused_and_fingerprint_before_execution(real_demo):
    settings, database, cli, _, _ = real_demo
    with worker_process(settings, database):
        with pytest.raises(ValueError, match="khóa"):
            with exclusive_worker(settings):
                pass
        filename = settings.runtime_dir / "test-worker-settings.json"
        duplicate = subprocess.run(
            [sys.executable, "-m", "app.manage", "worker"],
            env={
                **os.environ,
                "PYTHONPATH": str(PROJECT_ROOT / "web"),
                "BACKUPWEB_SETTINGS": str(filename),
            },
            capture_output=True,
            text=True,
            timeout=5,
        )
        assert duplicate.returncode != 0 and "khóa worker" in duplicate.stderr
    # Enqueue lúc worker tạm được advertise, đổi cấu hình rồi worker thật claim.
    with advertised(database, settings):
        job = submit(database, settings)
    settings.backup_config.write_text(settings.backup_config.read_text() + "\n")
    with worker_process(settings, database):
        result = until(lambda: terminal_job(database, job["id"]))
        assert result.state == "failed" and result.error_code == "configuration_changed"
    assert json.loads(cli("snapshots", "--json").stdout) == []


@pytest.mark.integration
@pytest.mark.parametrize("condition", ["incomplete", "wrong_password", "flock_busy"])
def test_real_backup_errors_not_success(real_demo, condition):
    settings, database, cli, source, password = real_demo
    lock_fd = None
    try:
        if condition == "incomplete":
            (source / "unreadable.txt").write_text("Nội dung giả không đọc được")
            (source / "unreadable.txt").chmod(0)
        elif condition == "wrong_password":
            password.write_text("synthetic-wrong-password-only\n")
        elif condition == "flock_busy":
            import fcntl

            repository = configuration(settings)["repository"]
            lock = Path(f"/tmp/backupctl-locks-{os.getuid()}") / (
                hashlib.sha256(repository.encode()).hexdigest() + ".lock"
            )
            lock_fd = os.open(lock, os.O_CREAT | os.O_RDWR, 0o600)
            fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with worker_process(settings, database):
            job = submit(database, settings)
            result = until(lambda: terminal_job(database, job["id"]))
            expected = {
                "incomplete": ("incomplete", 3),
                "wrong_password": ("failed", 12),
                "flock_busy": ("failed", 75),
                "restic_busy": ("failed", 11),
            }[condition]
            assert (result.state, result.cli_exit_code) == expected, result.error_code
            if condition == "incomplete":
                assert result.snapshot_id and result.error_code == "unreadable_files"
    finally:
        if lock_fd is not None:
            os.close(lock_fd)
        if (source / "unreadable.txt").exists():
            (source / "unreadable.txt").chmod(0o600)


def fake_restic(settings, source, mode):
    """Executable Restic giả; Bash CLI và audit thật, dữ liệu vẫn ở /tmp."""
    executable = source.parent / "controlled-restic"
    marker = source.parent / "owned-process.json"
    code = f"""#!{sys.executable}
import json, os, sys, time
if sys.argv[1:] == ['version']:
    print('restic 0.18.1')
    raise SystemExit(0)
if {mode!r} == 'busy':
    raise SystemExit(11)
if {mode!r} == 'incomplete-empty':
    raise SystemExit(3)
with open({str(marker)!r}, 'w') as stream:
    json.dump({{'pid':os.getpid()}}, stream)
if {mode!r} == 'slow':
    time.sleep(120)
else:
    for _ in range(2000):
        print(json.dumps({{'message_type':'status',
                          'detail':'synthetic-secret RESTIC_PASSWORD=hidden '+'x'*1000}}))
        print('password=synthetic-secret token=secret', file=sys.stderr)
    print(json.dumps({{'message_type':'summary','snapshot_id':'a'*64,
                      'total_files_processed':2,'password':'synthetic-secret'}}))
"""
    executable.write_text(code)
    executable.chmod(0o700)
    return settings.model_copy(update={"restic_path": executable}), marker


def process_is_live(marker):
    if not marker.exists():
        return False
    pid = json.loads(marker.read_text())["pid"]
    try:
        # Chỉ kiểm tra, không dùng PID đọc từ tệp để kill tiến trình.
        return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0] != "Z"
    except FileNotFoundError:
        return False


@pytest.mark.integration
def test_real_restic_lock_returns_11_without_unlock(real_demo):
    settings, database, cli, source, password = real_demo
    (source / "random.bin").write_bytes(os.urandom(16 * 1024 * 1024))
    cli("backup")
    repository = Path(configuration(settings)["repository"])
    check = subprocess.Popen(
        [
            "/usr/bin/restic",
            "--repo",
            str(repository),
            "--password-file",
            str(password),
            "check",
            "--read-data",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        deadline = time.monotonic() + 10
        while not list((repository / "locks").iterdir()):
            assert check.poll() is None and time.monotonic() < deadline
            time.sleep(0.001)
        check.send_signal(signal.SIGSTOP)
        # SIGSTOP chỉ tiến trình check được chính test Popen tạo; nó giữ khóa thật.
        locks_before = {p.name: p.read_bytes() for p in (repository / "locks").iterdir()}
        assert locks_before
        with worker_process(settings, database):
            job = submit(database, settings)
            result = until(lambda: terminal_job(database, job["id"]))
            assert (result.state, result.cli_exit_code, result.error_code) == (
                "failed",
                11,
                "repository_busy",
            )
        assert locks_before == {p.name: p.read_bytes() for p in (repository / "locks").iterdir()}
    finally:
        if check.poll() is None:
            check.send_signal(signal.SIGCONT)
            check.wait(30)


@pytest.mark.integration
@pytest.mark.parametrize("action", ["timeout", "stop", "crash"])
def test_owned_process_stops_and_job_never_retried(real_demo, action):
    settings, database, cli, source, _ = real_demo
    settings, marker = fake_restic(settings, source, "slow")
    if action == "timeout":
        settings = settings.model_copy(update={"backup_timeout_seconds": 1.5})
    unrelated = subprocess.Popen(["/usr/bin/sleep", "120"])
    try:
        with worker_process(settings, database) as worker:
            job = submit(database, settings)
            until(lambda: marker.exists() and process_is_live(marker))
            if action == "stop":
                worker.terminate()
                worker.wait(8)
            elif action == "crash":
                worker.kill()
                worker.wait(8)
            if action != "crash":
                result = until(lambda: terminal_job(database, job["id"]))
                assert result.state == "interrupted"
                assert result.error_code == (
                    "write_timeout" if action == "timeout" else "worker_stopped"
                )
            until(lambda: not process_is_live(marker))
            assert unrelated.poll() is None
        until(lambda: not lease_held(settings))
        # Restart không chạy lại; crash không có audit end => interrupted.
        with worker_process(settings, database):
            result = until(lambda: terminal_job(database, job["id"]))
            assert result.state == "interrupted" and result.reviewed_at is None
            until(lambda: capabilities(database, settings)["blocked"])
            with pytest.raises(Exception) as rejection:
                submit(database, settings)
            assert rejection.value.status_code == 409
        events = [
            json.loads(line)
            for line in (settings.backup_state / "events.jsonl").read_text().splitlines()
        ]
        assert (
            len(
                [
                    e
                    for e in events
                    if e.get("correlation_id") == job["id"] and e["phase"] == "start"
                ]
            )
            == 1
        )
        review_job(database, settings, job["id"])
        assert get_job(database, job["id"]).reviewed_at
        assert json.loads(cli("snapshots", "--json").stdout) == []
        assert unrelated.poll() is None
    finally:
        unrelated.terminate()
        unrelated.wait(5)


@pytest.mark.integration
def test_long_subprocess_output_drained_not_killed_and_redacted(real_demo):
    settings, database, _, source, _ = real_demo
    settings, _ = fake_restic(settings, source, "long")
    settings = settings.model_copy(update={"cli_output_limit_bytes": 1024})
    with worker_process(settings, database):
        job = submit(database, settings)
        result = until(lambda: terminal_job(database, job["id"]))
        assert result.state == "succeeded" and result.cli_exit_code == 0
        diagnostics = json.loads(result.diagnostics_json)
        assert diagnostics["output_truncated"] and diagnostics["stdout_bytes"] > 1024 * 1024
        assert result.snapshot_id == "a" * 64
    assert b"synthetic-secret" not in settings.database_path.read_bytes()
    with TestClient(create_app(settings), base_url=ORIGIN) as web:
        login(web)
        output = web.get("/api/jobs/" + job["id"]).text
        assert "synthetic-secret" not in output and "RESTIC_PASSWORD" not in output


@pytest.mark.integration
def test_recovery_uses_exact_correlated_audit_not_latest_snapshot(real_demo):
    settings, database, cli, source, _ = real_demo
    with worker_process(settings, database):
        first = submit(database, settings)
        completed = until(lambda: terminal_job(database, first["id"]))
        assert completed.state == "succeeded"
    original = completed.snapshot_id
    (source / "report.txt").write_text("Thay đổi từ CLI ngoài hàng đợi\n")
    cli("backup")
    with database.sessions.begin() as session:
        job = session.get(BackupJob, first["id"])
        job.state = "running"
        job.snapshot_id = None
        job.finished_at = None
    with worker_process(settings, database):
        recovered = until(lambda: terminal_job(database, first["id"]))
        assert recovered.state == "succeeded" and recovered.snapshot_id == original
        assert json.loads(recovered.diagnostics_json)["recovered_from_correlated_audit"]
    events = [
        json.loads(line)
        for line in (settings.backup_state / "events.jsonl").read_text().splitlines()
    ]
    assert (
        len([e for e in events if e.get("correlation_id") == first["id"] and e["phase"] == "start"])
        == 1
    )


def test_db_error_is_not_empty_list(client, database):
    login(client)
    with database.engine.begin() as connection:
        BackupJob.__table__.drop(connection)
    with TestClient(
        create_app(client.app.state.settings), base_url=ORIGIN, raise_server_exceptions=False
    ) as broken:
        login(broken)
        response = broken.get("/api/jobs")
    assert response.status_code == 500
    assert "items" not in response.json() and "SELECT" not in response.text


@pytest.mark.integration
def test_stale_heartbeat_does_not_prove_child_dead_or_allow_takeover(real_demo):
    settings, database, _, source, _ = real_demo
    settings, marker = fake_restic(settings, source, "slow")
    with worker_process(settings, database) as worker:
        try:
            job = submit(database, settings)
            until(lambda: marker.exists() and process_is_live(marker))
            worker.send_signal(signal.SIGSTOP)
            with database.sessions.begin() as session:
                session.execute(update(WorkerState).values(heartbeat=int(time.time()) - 120))
            cap = capabilities(database, settings)
            assert cap["worker"]["state"] == "stale" and not cap["worker"]["ready"]
            assert process_is_live(marker) and get_job(database, job["id"]).state == "running"
            with pytest.raises(ValueError, match="khóa"):
                with exclusive_worker(settings):
                    pass
        finally:
            worker.send_signal(signal.SIGCONT)
        worker.terminate()
        worker.wait(8)
    until(lambda: not process_is_live(marker))


@pytest.mark.integration
def test_incomplete_without_snapshot_still_incomplete(real_demo):
    settings, database, _, source, _ = real_demo
    settings, _ = fake_restic(settings, source, "incomplete-empty")
    with worker_process(settings, database):
        job = submit(database, settings)
        result = until(lambda: terminal_job(database, job["id"]))
        assert result.state == "incomplete" and result.cli_exit_code == 3
        assert result.snapshot_id is None


def test_source_symlink_retarget_rejected_after_enqueue(enabled, database, tmp_path):
    original = tmp_path / "original-source"
    changed = tmp_path / "changed-source"
    original.mkdir()
    changed.mkdir()
    link = tmp_path / "selected-source"
    link.symlink_to(original, target_is_directory=True)
    config = json.loads(enabled.backup_config.read_text())
    config["sources"] = [str(link)]
    enabled.backup_config.write_text(json.dumps(config))
    with advertised(database, enabled):
        queued = submit(database, enabled)
    # Nội dung JSON giữ nguyên; chỉ đích symlink thay đổi.
    content = enabled.backup_config.read_bytes()
    link.unlink()
    link.symlink_to(changed, target_is_directory=True)
    worker = Worker(database, enabled)
    claimed = worker.claim()
    with exclusive_worker(enabled) as lease:
        worker.execute(claimed, lease)
    result = get_job(database, queued["id"])
    assert result.state == "failed" and result.error_code == "configuration_changed"
    assert result.cli_exit_code is None and enabled.backup_config.read_bytes() == content
