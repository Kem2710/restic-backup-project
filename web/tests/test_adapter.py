import asyncio
import json
import shlex
import subprocess
import time
from pathlib import Path

import pytest
from conftest import login

from app.services.cli_adapter import CliAdapter, Operation


def sample_status():
    return {
        "schema_version": 1,
        "queried_at_epoch": 123,
        "query_exit_code": 70,
        "scope": {
            "config_file": "/test/config.json",
            "repository": "/test/repo",
            "hostname": "test",
            "sources": ["/test/data"],
        },
        "sources": [{"path": "/test/data", "readable": True}],
        "repository": {"state": "accessible", "accessible": True, "exit_code": 0},
        "latest_snapshot": None,
        "latest_matching_snapshot": None,
        "last_backup": None,
        "last_full_backup": None,
        "freshness": {"state": "unknown", "age_seconds": None, "max_backup_age_hours": 48},
        "systemd": {
            "manager": "unreachable",
            "query_exit_code": 70,
            "timer": None,
            "service": None,
        },
        "warnings": [{"code": "systemd_unavailable", "message": "test", "action": "test"}],
    }


def fake_cli(settings, tmp_path, stdout="", stderr="", code=0, body=None):
    out = tmp_path / "fake-out.json"
    err = tmp_path / "fake-err.txt"
    out.write_text(stdout)
    err.write_text(stderr)
    script = tmp_path / "fake CLI.sh"
    script.write_text(
        body
        if body is not None
        else (f"cat {shlex.quote(str(out))}\ncat {shlex.quote(str(err))} >&2\nexit {code}\n")
    )
    return settings.model_copy(update={"cli_path": script})


def run(settings, operation):
    return asyncio.run(CliAdapter(settings).run(operation))


def test_json_jsonlines_and_empty_logs(settings, tmp_path):
    event = {
        "timestamp": "2026-11-24T00:00:00+07:00",
        "action": "backup",
        "phase": "end",
        "result": "incomplete",
        "exit_code": 3,
    }
    s = fake_cli(settings, tmp_path, stdout=json.dumps(event) + "\n" + json.dumps(event))
    result = run(s, Operation.AUDIT)
    assert result.error is None and len(result.data) == 2
    assert result.data[0].result == "incomplete"
    result = run(fake_cli(settings, tmp_path), Operation.AUDIT)
    assert result.data == [] and result.exit_code == 0
    result = run(fake_cli(settings, tmp_path, stdout="[]"), Operation.SNAPSHOTS)
    assert result.data == [] and result.error is None


def test_partial_70_and_inactive_schedule(settings, tmp_path):
    result = run(
        fake_cli(
            settings,
            tmp_path,
            stdout=json.dumps(sample_status()),
            stderr="bus unavailable",
            code=70,
        ),
        Operation.STATUS,
    )
    assert (
        result.error is None and result.exit_code == 70 and result.data.freshness.state == "unknown"
    )
    assert result.stdout and result.stderr == "bus unavailable"
    schedule = {
        "manager": "reachable",
        "query_exit_code": 0,
        "timer": {"state": "inactive", "unit_file_state": "disabled"},
        "service": {"state": "succeeded", "active_state": "inactive"},
    }
    result = run(fake_cli(settings, tmp_path, stdout=json.dumps(schedule)), Operation.SCHEDULE)
    assert result.error is None and result.exit_code == 0
    assert result.data.timer.state == "inactive" and result.data.service.state == "succeeded"


@pytest.mark.parametrize(
    "text,operation",
    [
        ("not json", Operation.STATUS),
        ("{}", Operation.STATUS),
        ("null", Operation.SNAPSHOTS),
        ("[]\nnot-json", Operation.AUDIT),
    ],
)
def test_malformed_output(settings, tmp_path, text, operation):
    assert run(fake_cli(settings, tmp_path, stdout=text), operation).error == "invalid_output"


def test_errors_are_not_empty_data(settings, tmp_path):
    r = run(
        fake_cli(settings, tmp_path, stdout="[]", stderr="synthetic failure", code=12),
        Operation.SNAPSHOTS,
    )
    assert r.error == "cli_failed" and r.data is None and r.exit_code == 12
    r = run(settings.model_copy(update={"cli_path": tmp_path / "missing"}), Operation.STATUS)
    assert r.error == "executable_missing"
    r = run(settings.model_copy(update={"bash_path": tmp_path / "missing"}), Operation.STATUS)
    assert r.error == "executable_missing"


@pytest.mark.parametrize("stream", ["stdout", "stderr"])
def test_output_limit_combined(settings, tmp_path, stream):
    s = fake_cli(settings, tmp_path, **{stream: "x" * 20000})
    s = s.model_copy(update={"cli_output_limit_bytes": 1024})
    assert run(s, Operation.STATUS).error == "output_limit"


def running(pid):
    stat = Path(f"/proc/{pid}/stat")
    try:
        return stat.read_text().split()[2] != "Z"
    except (FileNotFoundError, ProcessLookupError):
        return False


def assert_stopped(pid):
    # SIGKILL can be pending while /proc still briefly reports the old state.
    # Check bounded eventual termination, not one racy scheduler observation.
    deadline = time.monotonic() + 1
    while running(pid) and time.monotonic() < deadline:
        time.sleep(0.01)
    assert not running(pid)


def test_timeout_kills_owned_children_only(settings, tmp_path):
    pidfile = tmp_path / "child.pid"
    s = fake_cli(
        settings, tmp_path, body=f"sleep 60 &\necho $! > {shlex.quote(str(pidfile))}\nwait\n"
    )
    s = s.model_copy(update={"cli_timeout_seconds": 0.3})
    unrelated = subprocess.Popen(["/usr/bin/sleep", "60"], start_new_session=True)
    try:
        result = run(s, Operation.STATUS)
        assert result.error == "timeout" and result.exit_code != 0
        assert_stopped(int(pidfile.read_text()))
        assert unrelated.poll() is None
    finally:
        unrelated.terminate()
        unrelated.wait()


def test_cancel_kills_children_and_does_not_block_eventloop(settings, tmp_path):
    pidfile = tmp_path / "cancel.pid"
    s = fake_cli(
        settings, tmp_path, body=f"sleep 60 &\necho $! > {shlex.quote(str(pidfile))}\nwait\n"
    )

    async def scenario():
        task = asyncio.create_task(CliAdapter(s).run(Operation.STATUS))
        ticks = 0
        while not pidfile.exists() and ticks < 100:
            ticks += 1
            await asyncio.sleep(0.01)
        assert pidfile.exists() and ticks > 0
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(scenario())
    assert_stopped(int(pidfile.read_text()))


def test_fixed_arguments_environment_and_injection(settings, tmp_path, monkeypatch):
    marker = tmp_path / "never-created"
    config = tmp_path / f"config $(touch {marker.name}); with spaces.json"
    capture = tmp_path / "captured.args"
    s = fake_cli(
        settings,
        tmp_path,
        body=f"printf '%s\\n' \"$@\" > {shlex.quote(str(capture))}\nprintf '[]'\n",
    )
    s = s.model_copy(update={"backup_config": config})
    adapter = CliAdapter(s)
    assert asyncio.run(adapter.run(Operation.SNAPSHOTS)).error is None
    assert capture.read_text().splitlines() == ["--config", str(config), "snapshots", "--json"]
    assert not marker.exists()
    monkeypatch.setenv("RESTIC_PASSWORD", "never-forward-this")
    monkeypatch.setenv("BASH_ENV", "/bad/script")
    env = adapter.environment()
    assert "RESTIC_PASSWORD" not in env and "BASH_ENV" not in env
    assert env["HOME"] == str(settings.account_home)
    assert env["XDG_STATE_HOME"] == str(settings.backup_state.parent)
    with pytest.raises(ValueError):
        adapter.command("backup")


def test_http_partial_errors_pagination_and_selected_fields(client, settings, tmp_path):
    assert login(client).status_code == 200
    client.app.state.adapter = CliAdapter(
        fake_cli(
            settings,
            tmp_path,
            stdout=json.dumps(sample_status()),
            stderr="sensitive-text-not-for-http",
            code=70,
        )
    )
    r = client.get("/api/status")
    assert r.status_code == 207 and r.json()["outcome"] == "partial"
    assert (
        r.json()["cli"]["exit_code"] == 70 and r.json()["data"]["freshness"]["state"] == "unknown"
    )
    assert "sensitive-text-not-for-http" not in r.text
    snapshots = [
        {
            "id": str(i),
            "time": f"2026-11-{i + 1:02}T01:00:00+07:00",
            "hostname": "test",
            "paths": ["/data"],
            "password_file": "do-not-forward",
        }
        for i in range(3)
    ]
    client.app.state.adapter = CliAdapter(
        fake_cli(settings, tmp_path, stdout=json.dumps(snapshots))
    )
    r = client.get("/api/snapshots?limit=1&offset=1")
    assert r.status_code == 200 and r.json()["data"]["available"] == 3
    assert r.json()["data"]["items"][0]["id"] == "1"
    assert "do-not-forward" not in r.text
    assert client.get("/api/snapshots?limit=500").status_code == 422
    assert client.get("/api/snapshots?command=backup").status_code == 422
    client.app.state.adapter = CliAdapter(fake_cli(settings, tmp_path, stdout="[]", code=1))
    r = client.get("/api/snapshots")
    assert r.status_code == 502 and r.json()["data"] is None
    client.app.state.adapter = CliAdapter(
        fake_cli(settings, tmp_path, stdout="x" * 20000).model_copy(
            update={"cli_output_limit_bytes": 1024}
        )
    )
    r = client.get("/api/audit")
    assert r.status_code == 502 and r.json()["error"]["code"] == "output_limit"
    client.app.state.adapter = CliAdapter(
        fake_cli(settings, tmp_path, body="sleep 5\n").model_copy(
            update={"cli_timeout_seconds": 0.1}
        )
    )
    r = client.get("/api/status")
    assert r.status_code == 504 and r.json()["error"]["code"] == "timeout"


def test_no_write_routes(client):
    assert login(client).status_code == 200
    for path in ["/api/backup", "/api/restore", "/api/configure", "/api/schedule/enable"]:
        assert client.post(path).status_code == 404
    assert client.get("/api/status?config=/other/path").status_code == 422
    assert client.get("/api/schedule?command=enable").status_code == 422


@pytest.mark.parametrize("state", ["unknown", "overdue", "fresh"])
def test_business_state_not_overwritten_by_http_success(client, settings, tmp_path, state):
    assert login(client).status_code == 200
    document = sample_status()
    document["query_exit_code"] = 0
    document["freshness"]["state"] = state
    client.app.state.adapter = CliAdapter(fake_cli(settings, tmp_path, stdout=json.dumps(document)))
    response = client.get("/api/status")
    assert response.status_code == 200
    assert response.json()["data"]["freshness"]["state"] == state
    # outcome describes the query, never a claim that the backup is complete.
    assert response.json()["outcome"] == "ok"


def test_audit_pagination_drops_raw_detail_and_never_hides_bad_lines(client, settings, tmp_path):
    assert login(client).status_code == 200
    document = {
        "timestamp": "2026-11-24T00:00:00+07:00",
        "action": "backup",
        "phase": "end",
        "result": "incomplete",
        "exit_code": 3,
        "detail": "synthetic-secret-never-forward",
    }
    client.app.state.adapter = CliAdapter(
        fake_cli(settings, tmp_path, stdout="\n".join(json.dumps(document) for _ in range(4)))
    )
    response = client.get("/api/audit?limit=1&offset=2")
    assert response.status_code == 200
    assert response.json()["data"]["available"] == 4
    assert response.json()["data"]["items"][0]["result"] == "incomplete"
    assert "synthetic-secret-never-forward" not in response.text
    client.app.state.adapter = CliAdapter(
        fake_cli(settings, tmp_path, stdout=json.dumps(document) + "\nmalformed\n")
    )
    response = client.get("/api/audit")
    assert response.status_code == 502 and response.json()["data"] is None
