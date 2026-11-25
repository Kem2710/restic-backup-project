"""Đợt 4: restore thật trong /tmp, giữ đúng phiên bản và hash ngoài nguồn."""

import concurrent.futures
import hashlib
import json
import os
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
from conftest import ORIGIN, login
from fastapi.testclient import TestClient
from test_jobs import (
    advertised,
    headers,
    real_demo,  # noqa: F401
    until,  # noqa: F401
    worker_process,
)

from app.main import create_app
from app.models import RestoreJob
from app.services.jobs import configuration


@pytest.fixture
def restore_demo(real_demo):  # noqa: F811
    settings, database, cli, source, password = real_demo
    settings = settings.model_copy(update={"allow_restore_jobs": True})
    extra = source.parent / "nguồn cấu hình"
    extra.mkdir()
    (extra / "app.conf").write_text("mode=synthetic\n")
    cli("configure", "--source", str(source), "--source", str(extra))
    weird = source / "Thư mục [a]*? \"nháy'"
    weird.mkdir()
    (weird / "Tệp [1]*?.txt").write_text("Dữ liệu tiếng Việt phiên bản một\n")
    (source / "deleted.txt").write_text("File sẽ bị xóa nhầm\n")
    (source / "report.txt").write_text("Phiên bản một\n")
    expected1 = {
        str(p.relative_to(source)): p.read_bytes() for p in source.rglob("*") if p.is_file()
    }
    first = json.loads(
        next(
            line
            for line in cli("backup", "--json").stdout.splitlines()
            if json.loads(line).get("message_type") == "summary"
        )
    )["snapshot_id"]
    (source / "report.txt").write_text("Phiên bản hai đã thay đổi\n")
    (source / "deleted.txt").unlink()
    expected2 = {
        str(p.relative_to(source)): p.read_bytes() for p in source.rglob("*") if p.is_file()
    }
    second = json.loads(
        next(
            line
            for line in cli("backup", "--json").stdout.splitlines()
            if json.loads(line).get("message_type") == "summary"
        )
    )["snapshot_id"]
    expected_file = source.parent / "expected-sha256.json"
    expected_file.write_text(
        json.dumps(
            {
                label: {name: hashlib.sha256(value).hexdigest() for name, value in values.items()}
                for label, values in [("v1", expected1), ("v2", expected2)]
            },
            ensure_ascii=False,
        )
    )
    with TestClient(create_app(settings), base_url=ORIGIN) as client:
        assert login(client).status_code == 200
        yield settings, database, cli, source, client, first, second, expected1, expected2


def body(settings, identifier, selected=None):
    return {
        "snapshot_id": identifier,
        "confirmation_fingerprint": configuration(settings)["fingerprint"],
        "restore_mode": "selected" if selected else "all",
        "selected_path": selected,
    }


def submit_restore(client, settings, identifier, selected=None, key=None):
    return client.post(
        "/api/jobs/restore", json=body(settings, identifier, selected), headers=headers(client, key)
    )


def terminal_restore(database, identifier):
    with database.sessions() as session:
        job = session.get(RestoreJob, identifier)
        return job if job and job.state not in ("queued", "running") else None


def finish_restore(client, settings, database, identifier, selected=None):
    response = submit_restore(client, settings, identifier, selected)
    assert response.status_code == 202, response.text
    queued = response.json()
    result = until(lambda: terminal_restore(database, queued["id"]))
    assert result.state == "succeeded", (
        result.error_code,
        result.cli_exit_code,
        result.summary_json,
        result.diagnostics_json,
    )
    return client.get("/api/jobs/" + queued["id"]).json()


def test_restore_auth_permissions_and_strict_input(client, settings):
    valid = {"snapshot_id": "a" * 64, "confirmation_fingerprint": "b" * 64, "restore_mode": "all"}
    assert client.post("/api/jobs/restore", json=valid).status_code == 401
    assert client.get("/api/snapshots/latest/files").status_code == 401
    login(client)
    assert client.post("/api/jobs/restore", json=valid).status_code == 403
    protected = headers(client)
    assert client.post("/api/jobs/restore", json=valid, headers=protected).status_code == 403
    assert (
        client.post(
            "/api/jobs/restore", json=valid, headers={**protected, "Origin": "http://evil.test"}
        ).status_code
        == 403
    )
    for changed in (
        {**valid, "target": "/tmp/arbitrary"},
        {**valid, "snapshot_id": "latest"},
        {**valid, "snapshot_id": "abc"},
        {**valid, "restore_mode": "selected", "selected_path": "/a/../b"},
        {**valid, "restore_mode": "all", "selected_path": "/file"},
    ):
        assert client.post("/api/jobs/restore", json=changed, headers=protected).status_code == 422
    assert settings.allow_restore_jobs is False


@pytest.mark.integration
def test_browse_exact_paths_pagination_errors_and_no_audit_write(restore_demo):
    settings, _, _, source, client, first, second, _, _ = restore_demo
    audit = (settings.backup_state / "events.jsonl").read_bytes()
    for reference in ("latest", second[:8], second):
        response = client.get(
            f"/api/snapshots/{reference}/files", params={"path": str(source), "limit": 1}
        )
        assert response.status_code == 200, response.text
        data = response.json()
        assert data["snapshot"]["id"] == second and len(data["items"]) == 1
        assert data["total"] == 2 and data["has_more"]
        assert data["limits"]["scope"] == "adapter-full-tree"
    old = client.get(f"/api/snapshots/{first}/files", params={"path": str(source)}).json()
    assert {item["name"] for item in old["items"]} == {
        "report.txt",
        "deleted.txt",
        "Thư mục [a]*? \"nháy'",
    }
    weird = next(item for item in old["items"] if item["type"] == "dir")
    leaf = client.get(f"/api/snapshots/{first}/files", params={"path": weird["path"]}).json()
    assert leaf["items"][0]["name"] == "Tệp [1]*?.txt"
    assert (
        client.get(f"/api/snapshots/{first}/files", params={"path": "/missing"}).status_code == 404
    )
    assert client.get("/api/snapshots/" + "f" * 64 + "/files").status_code == 404
    for path in ("/a/../b", "//root", "/a/./b"):
        assert client.get(f"/api/snapshots/{first}/files", params={"path": path}).status_code == 422
    assert audit == (settings.backup_state / "events.jsonl").read_bytes()
    assert not list(settings.backup_state.glob("task.*"))


@pytest.mark.integration
def test_real_versions_full_restore_deleted_source_and_hashes(restore_demo):
    settings, database, cli, source, client, first, second, v1, v2 = restore_demo
    backup_status = client.get("/api/status").json()["data"]["last_full_backup"]
    shutil.rmtree(source)
    with worker_process(settings, database):
        restored = []
        for identifier, expected in ((first, v1), (second, v2)):
            job = finish_restore(client, settings, database, identifier)
            target = Path(job["target_path"])
            recovered = target / str(source).lstrip("/")
            actual = {
                str(p.relative_to(recovered)): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in recovered.rglob("*")
                if p.is_file()
            }
            assert actual == {
                name: hashlib.sha256(value).hexdigest() for name, value in expected.items()
            }
            restored.append(target)
        assert restored[0] != restored[1]
        assert (restored[0] / str(source).lstrip("/") / "deleted.txt").is_file()
        assert not (restored[1] / str(source).lstrip("/") / "deleted.txt").exists()
        assert not source.exists()
    after = client.get("/api/status").json()["data"]
    assert after["last_full_backup"] == backup_status
    events = [
        json.loads(line)
        for line in (settings.backup_state / "events.jsonl").read_text().splitlines()
    ]
    restores = [
        event for event in events if event["action"] == "restore" and event["phase"] == "end"
    ]
    assert len(restores) == 2 and all(event["exit_code"] == 0 for event in restores)
    assert all(json.loads(event["detail"])["verified"] for event in restores)


@pytest.mark.integration
@pytest.mark.parametrize("mode", ["file", "directory"])
def test_real_selected_literal_globs_unicode_and_quotes(restore_demo, mode):
    settings, database, _, source, client, first, _, expected, _ = restore_demo
    relative = "Thư mục [a]*? \"nháy'"
    selected = source / relative
    if mode == "file":
        selected = selected / "Tệp [1]*?.txt"
    with worker_process(settings, database):
        job = finish_restore(client, settings, database, first, str(selected))
    target = Path(job["target_path"]) / str(source).lstrip("/")
    actual = {str(p.relative_to(target)): p.read_bytes() for p in target.rglob("*") if p.is_file()}
    assert actual == {
        name: data for name, data in expected.items() if name.startswith(relative + "/")
    }
    assert not (target / "report.txt").exists()


@pytest.mark.integration
def test_restore_idempotency_and_shared_active_scope(restore_demo):
    settings, database, _, _, client, first, second, _, _ = restore_demo
    with advertised(database, settings):
        key = str(uuid.uuid4())
        one = submit_restore(client, settings, first, key=key)
        two = submit_restore(client, settings, first, key=key)
        assert one.status_code == two.status_code == 202 and one.json()["id"] == two.json()["id"]
        assert submit_restore(client, settings, second, key=key).status_code == 409
        backup = client.post(
            "/api/jobs/backup",
            json={"confirmation_fingerprint": configuration(settings)["fingerprint"]},
            headers=headers(client),
        )
        assert backup.status_code == 409
    # Snapshot không còn: cùng key vẫn trả bản ghi cũ trước truy vấn CLI.
    duplicate = submit_restore(client, settings, first, key=key)
    assert duplicate.status_code == 202
    assert client.get("/api/jobs").json()["total"] == 1


@pytest.mark.integration
def test_latest_is_pinned_before_worker_and_missing_snapshot_rejected(restore_demo):
    settings, database, cli, source, client, first, second, _, v2 = restore_demo
    latest = client.get("/api/snapshots/latest/files").json()["snapshot"]["id"]
    assert latest == second
    with advertised(database, settings):
        response = submit_restore(client, settings, latest)
        assert response.status_code == 202
        identifier = response.json()["id"]
    (source / "report.txt").write_text("Phiên bản ba sau enqueue\n")
    cli("backup")
    with worker_process(settings, database):
        result = until(lambda: terminal_restore(database, identifier))
        assert result.state == "succeeded" and result.snapshot_id == second
        assert (
            Path(result.target_path) / str(source).lstrip("/") / "report.txt"
        ).read_bytes() == v2["report.txt"]
    with advertised(database, settings):
        missing = submit_restore(client, settings, first)
        assert missing.status_code == 202
    config = json.loads(settings.backup_config.read_text())
    import subprocess

    subprocess.run(
        [
            "/usr/bin/restic",
            "--repo",
            config["repository"],
            "--password-file",
            config["password_file"],
            "forget",
            first,
        ],
        capture_output=True,
        check=True,
        timeout=30,
    )
    with worker_process(settings, database):
        failed = until(lambda: terminal_restore(database, missing.json()["id"]))
        assert failed.state == "failed" and failed.error_code == "snapshot_or_selection_missing"
        assert not Path(failed.target_path).exists()


@pytest.mark.integration
@pytest.mark.parametrize(
    "change", ["existing_target", "target_symlink", "root_symlink", "config_changed"]
)
def test_target_rechecked_before_worker_without_overwrite(restore_demo, change):
    settings, database, _, source, client, first, _, _, _ = restore_demo
    with advertised(database, settings):
        response = submit_restore(client, settings, first)
        assert response.status_code == 202
    target = Path(response.json()["target_path"])
    marker = source.parent / "untouched-marker"
    marker.write_text("Giữ nguyên dữ liệu giả\n")
    if change == "existing_target":
        target.mkdir(parents=True)
        (target / "keep.txt").write_text("Không ghi đè\n")
    elif change == "target_symlink":
        target.parent.mkdir(parents=True, exist_ok=True)
        target.symlink_to(source, target_is_directory=True)
    elif change == "root_symlink":
        target.parent.symlink_to(source, target_is_directory=True)
    else:
        settings.backup_config.write_text(settings.backup_config.read_text() + "\n")
    with worker_process(settings, database):
        job = until(lambda: terminal_restore(database, response.json()["id"]))
        assert job.state == "failed" and job.error_code in {
            "unsafe_restore_target",
            "configuration_changed",
        }
    assert marker.read_text() == "Giữ nguyên dữ liệu giả\n"
    if change == "existing_target":
        assert (target / "keep.txt").read_text() == "Không ghi đè\n"


@pytest.mark.integration
@pytest.mark.parametrize("kind", ["runtime", "old_source", "symlink", "unsafe_parent"])
def test_unsafe_parent_and_original_snapshot_source_guard(restore_demo, kind):
    settings, _, cli, source, client, first, _, _, _ = restore_demo
    config = json.loads(settings.backup_config.read_text())
    if kind == "runtime":
        config["restore_dir"] = str(settings.runtime_dir / "recovery")
    elif kind == "old_source":
        other = source.parent / "new-source"
        other.mkdir()
        cli("configure", "--source", str(other))
        config = json.loads(settings.backup_config.read_text())
        config["restore_dir"] = str(source / "recovery")
    elif kind == "unsafe_parent":
        parent = source.parent / "shared-parent"
        parent.mkdir(mode=0o777)
        parent.chmod(0o777)
        actual = parent / "private-root"
        actual.mkdir(mode=0o700)
        config["restore_dir"] = str(actual)
    else:
        actual = source.parent / "actual-restore-root"
        actual.mkdir()
        linked = source.parent / "linked-restore-root"
        linked.symlink_to(actual, target_is_directory=True)
        config["restore_dir"] = str(linked)
    settings.backup_config.write_text(json.dumps(config))
    with advertised(client.app.state.database, settings):
        response = submit_restore(client, settings, first)
        assert response.status_code == 409, response.text
        assert response.json()["detail"]["code"] == "unsafe_restore_target"
    assert not list(source.rglob("web-restore-*"))


def test_stage3_migration_keeps_jobs_auth_and_backup_constraint(settings):
    from sqlalchemy import text

    from app.database import Database
    from app.migrations import migrate, ready
    from app.models import Admin, BackupJob, LoginLimit, LoginSession, SchemaMigration, WorkerState
    from app.security import create_admin

    db = Database(settings)
    for table in (
        Admin.__table__,
        LoginSession.__table__,
        LoginLimit.__table__,
        SchemaMigration.__table__,
        WorkerState.__table__,
        BackupJob.__table__,
    ):
        table.create(db.engine)
    create_admin(db, "old-admin", "synthetic-password-stage3", "synthetic-password-stage3")
    with db.sessions.begin() as session:
        session.add(SchemaMigration(version=3, applied_at=123))
        session.add(WorkerState(id=1, revision=7, phase="stopped"))
        session.add(LoginSession(token_hash="b" * 64, admin_id=1, expires_at=9999999999))
        session.add(LoginLimit(id=1, attempts=4, window_end=9999999999))
        session.add(
            BackupJob(
                id="a" * 36,
                operation="backup",
                requester="old-admin",
                idempotency_key="c" * 36,
                created_at=123,
                state="succeeded",
                config_file="/demo/config",
                repository="/demo/repo",
                scope_key="d" * 64,
                fingerprint="e" * 64,
                correlation_id="f" * 36,
                snapshot_id="1" * 64,
            )
        )

    def snapshot():
        with db.engine.connect() as conn:
            return [
                conn.execute(text(f"SELECT * FROM {table}")).fetchall()
                for table in (
                    "admin",
                    "login_sessions",
                    "login_limit",
                    "backup_jobs",
                    "worker_state",
                )
            ]

    before = snapshot()
    assert not ready(db)
    with db.engine.connect() as conn:
        ddl = conn.execute(text("SELECT sql FROM sqlite_master WHERE name='backup_jobs'")).scalar()
    migrate(db)
    migrate(db)
    assert ready(db) and before == snapshot()
    with db.engine.connect() as conn:
        assert (
            ddl
            == conn.execute(text("SELECT sql FROM sqlite_master WHERE name='backup_jobs'")).scalar()
        )
    db.close()


@pytest.mark.integration
def test_restore_only_permission_worker_and_empty_file(restore_demo):
    settings, database, cli, source, client, _, _, _, _ = restore_demo
    (source / "empty.txt").touch()
    result = cli("backup", "--json")
    latest = json.loads(
        next(
            line
            for line in result.stdout.splitlines()
            if json.loads(line).get("message_type") == "summary"
        )
    )["snapshot_id"]
    selected = settings.model_copy(update={"allow_backup_jobs": False})
    client.app.state.settings = selected
    with worker_process(selected, database):
        job = finish_restore(client, selected, database, latest, str(source / "empty.txt"))
        restored = Path(job["target_path"]) / str(source).lstrip("/") / "empty.txt"
        assert restored.is_file() and restored.stat().st_size == 0
        assert client.get("/api/jobs/capabilities").json()["enabled"] is False
        assert client.get("/api/jobs/capabilities").json()["restore_enabled"] is True


@pytest.mark.integration
def test_restore_concurrent_same_key_and_reverse_contention(restore_demo):
    settings, database, _, _, client, first, _, _, _ = restore_demo
    with advertised(database, settings):
        key = str(uuid.uuid4())
        protected = headers(client, key)
        data = body(settings, first)
        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
            results = list(
                pool.map(
                    lambda _: client.post("/api/jobs/restore", json=data, headers=protected),
                    range(3),
                )
            )
        assert {response.status_code for response in results} == {202}
        assert len({response.json()["id"] for response in results}) == 1
        with database.sessions.begin() as session:
            session.get(RestoreJob, results[0].json()["id"]).state = "failed"
        backup = client.post(
            "/api/jobs/backup",
            json={"confirmation_fingerprint": configuration(settings)["fingerprint"]},
            headers=headers(client),
        )
        assert backup.status_code == 202
        assert submit_restore(client, settings, first).status_code == 409


@pytest.mark.integration
@pytest.mark.parametrize("action", ["timeout", "stop", "crash"])
def test_restore_interrupted_keeps_partial_and_never_retries(restore_demo, action):
    from app.worker import review_job

    settings, database, _, source, client, first, _, _, _ = restore_demo
    shim = source.parent / "delayed-restore"
    marker = source.parent / "restore-started"
    shim.write_text(f"""#!{sys.executable}
import os,sys,time
from pathlib import Path
if 'restore' in sys.argv:
    target=Path(sys.argv[sys.argv.index('--target')+1])
    (target/'partial.txt').write_text('Kết quả một phần để đối chiếu')
    Path({str(marker)!r}).touch()
    time.sleep(120)
os.execv('/usr/bin/restic',['/usr/bin/restic',*sys.argv[1:]])
""")
    shim.chmod(0o700)
    settings = settings.model_copy(
        update={"restic_path": shim, "restore_timeout_seconds": 3 if action == "timeout" else 3600}
    )
    client.app.state.settings = settings
    unrelated = subprocess.Popen(["/usr/bin/sleep", "120"])
    try:
        with worker_process(settings, database) as worker:
            response = submit_restore(client, settings, first)
            assert response.status_code == 202, response.text
            identifier = response.json()["id"]
            until(marker.exists)
            if action == "stop":
                worker.terminate()
                worker.wait(8)
            elif action == "crash":
                worker.kill()
                worker.wait(8)
            if action != "crash":
                job = until(lambda: terminal_restore(database, identifier))
                assert job.state == "interrupted"
        from app.services.jobs import lease_held

        until(lambda: not lease_held(settings))
        with worker_process(settings, database):
            job = until(lambda: terminal_restore(database, identifier))
            assert job.state == "interrupted" and job.snapshot_id == first
            assert (
                Path(job.target_path) / "partial.txt"
            ).read_text() == "Kết quả một phần để đối chiếu"
            refusal = submit_restore(client, settings, first)
            assert (
                refusal.status_code == 409 and refusal.json()["detail"]["code"] == "review_required"
            )
        events = [
            json.loads(line)
            for line in (settings.backup_state / "events.jsonl").read_text().splitlines()
        ]
        assert (
            len(
                [
                    event
                    for event in events
                    if event.get("correlation_id") == identifier and event["phase"] == "start"
                ]
            )
            == 1
        )
        review_job(database, settings, identifier)
        assert (Path(job.target_path) / "partial.txt").exists() and unrelated.poll() is None
    finally:
        unrelated.terminate()
        unrelated.wait(5)


@pytest.mark.integration
def test_restore_recovery_requires_verified_correlated_result(restore_demo):
    settings, database, _, source, client, first, _, expected, _ = restore_demo
    with worker_process(settings, database):
        job = finish_restore(client, settings, database, first)
    restored = Path(job["target_path"]) / str(source / "deleted.txt").lstrip("/")
    before = restored.read_bytes()
    with database.sessions.begin() as session:
        old = session.get(RestoreJob, job["id"])
        old.state = "running"
        old.finished_at = None
    with worker_process(settings, database):
        recovered = until(lambda: terminal_restore(database, job["id"]))
        assert recovered.state == "succeeded" and recovered.snapshot_id == first
        assert json.loads(recovered.diagnostics_json)["recovered_from_correlated_audit"]
    assert restored.read_bytes() == before == expected["deleted.txt"]


@pytest.mark.parametrize("condition", ["ambiguous", "output_limit", "node_limit"])
def test_browse_fake_limits_and_ambiguity_never_empty(settings, database, tmp_path, condition):
    from conftest import PASSWORD

    from app.security import create_admin

    config = {
        "repository": str(tmp_path / "repo"),
        "password_file": str(tmp_path / "secure/password"),
        "sources": [str(tmp_path / "source")],
    }
    settings.backup_config.write_text(json.dumps(config))
    fake = tmp_path / "fake-ls.sh"
    if condition == "ambiguous":
        fake.write_text('echo "Snapshot ID not found or ambiguous." >&2\nexit 65\n')
    elif condition == "output_limit":
        fake.write_text("head -c 4096 /dev/zero | tr '\\0' x\n")
    else:
        lines = [
            {
                "struct_type": "snapshot",
                "id": "a" * 64,
                "time": "2026-11-24T01:00:00Z",
                "hostname": "synthetic",
                "paths": ["/synthetic"],
            }
        ]
        lines.extend(
            {"struct_type": "node", "path": f"/file-{index}", "type": "file", "size": 1}
            for index in range(101)
        )
        fixture = tmp_path / "synthetic-listing.jsonl"
        fixture.write_text("\n".join(json.dumps(line) for line in lines) + "\n")
        import shlex

        fake.write_text(f"cat {shlex.quote(str(fixture))}\n")
    selected = settings.model_copy(
        update={
            "cli_path": fake,
            "cli_output_limit_bytes": 1024 if condition == "output_limit" else 4 * 1024 * 1024,
            "snapshot_max_nodes": 100,
        }
    )
    create_admin(database, "admin", PASSWORD, PASSWORD)
    with TestClient(create_app(selected), base_url=ORIGIN) as client:
        login(client)
        response = client.get("/api/snapshots/latest/files")
        assert response.status_code == (404 if condition == "ambiguous" else 502)
        assert "items" not in response.json()
        if condition != "ambiguous":
            assert response.json()["detail"]["code"] == "output_limit"


@pytest.mark.integration
def test_restore_respects_repository_flock_shared_with_backup(restore_demo):
    import fcntl

    settings, database, _, _, client, first, _, _, _ = restore_demo
    with advertised(database, settings):
        response = submit_restore(client, settings, first)
        assert response.status_code == 202
    repository = configuration(settings)["repository"]
    lock = Path(f"/tmp/backupctl-locks-{os.getuid()}") / (
        hashlib.sha256(repository.encode()).hexdigest() + ".lock"
    )
    descriptor = os.open(lock, os.O_CREAT | os.O_RDWR, 0o600)
    try:
        # Khóa thực, cùng file flock của backupctl backup; không sửa/xóa file khóa.
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with worker_process(settings, database):
            job = until(lambda: terminal_restore(database, response.json()["id"]))
            assert (
                job.state == "failed"
                and job.cli_exit_code == 75
                and job.error_code == "repository_busy"
            )
            assert not Path(job.target_path).exists()
    finally:
        os.close(descriptor)
