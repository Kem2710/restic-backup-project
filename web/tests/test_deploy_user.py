"""Unit thật được verify offline; quản lý service chỉ mô phỏng và file trong /tmp."""

import fcntl
import json
import os
import shlex
import socket
import subprocess
from types import SimpleNamespace

import pytest

from app import deploy_user as deploy
from app.settings import PROJECT_ROOT


class Manager:
    def __init__(self):
        self.active = "inactive"
        self.enabled = "disabled"
        self.calls = []
        self.fail = 0

    def inspect(self, directory):
        return {
            n: {"ActiveState": self.active, "UnitFileState": self.enabled} for n in deploy.NAMES
        }

    def run(self, *args):
        self.calls.append(args)
        assert args == ("daemon-reload",)
        if self.fail:
            self.fail -= 1
            raise ValueError("fake manager unavailable")


@pytest.fixture
def deployment(tmp_path):
    directory = tmp_path / "account/.config/systemd/user"
    settings = SimpleNamespace(account_home=tmp_path / "account")
    units = deploy.render(tmp_path / "settings with space.json", settings)
    return directory, units, Manager()


def test_render_verify_and_clean_environment(deployment, monkeypatch, tmp_path):
    _, units, _ = deployment
    root = tmp_path / 'project space % $ ; " ký tự'
    python = root / "web/.venv/bin/python"
    python.parent.mkdir(parents=True)
    # Venv interpreter là symlink thật; phải giữ đường dẫn qua venv trong unit.
    python.symlink_to(PROJECT_ROOT / "web/.venv/bin/python")
    filename = tmp_path / 'settings % $ " with space.json'
    units = deploy.render(filename, SimpleNamespace(account_home=tmp_path / "account"), root)
    deploy.verify(units)
    monkeypatch.setenv("BACKUPWEB_AI_MODEL", "ambient-secret-do-not-copy")
    monkeypatch.setenv("GEMINI_API_KEY", "ambient-key-do-not-copy")
    for name, command in zip(deploy.NAMES, ("serve", "worker"), strict=True):
        unit = units[name]
        assert "Requires=" not in unit and "PartOf=" not in unit
        assert "KillMode=mixed" in unit and "Restart=on-failure" in unit
        assert "StartLimitBurst=3" in unit and "StandardError=journal" in unit
        assert "ambient" not in unit and "GEMINI_API_KEY" not in unit
        assert "EnvironmentFile=" not in unit
        line = next(line for line in unit.splitlines() if line.startswith("ExecStart="))[10:]
        # Dùng subset escape đã sinh: systemd giải %% và $$ trước execve.
        args = shlex.split(line.replace("%%", "%").replace("$$", "$"))
        assert args[-4:] == [str(python), "-m", "app.manage", command]
        # Gọi env -i với Python giả lập đọc argv/env, không chạy web hoặc worker.
        env_args = args[:-4]
        code = "import os,json;print(json.dumps(dict(os.environ)))"
        result = subprocess.run(
            [*env_args, str(python), "-c", code], capture_output=True, text=True, check=True
        )
        environment = json.loads(result.stdout)
        assert environment["BACKUPWEB_SETTINGS"] == str(filename)
        assert environment["PYTHONPATH"] == str(root / "web")
        assert not any(k in environment for k in ("GEMINI_API_KEY", "BACKUPWEB_AI_MODEL"))
    assert "TimeoutStopSec=45" in units[deploy.NAMES[1]]
    assert "TimeoutStopSec=150" in units[deploy.NAMES[0]]


def test_collision_replace_uninstall_and_rollback(deployment, tmp_path):
    directory, units, manager = deployment
    directory.mkdir(mode=0o700, parents=True)
    original = "[Service]\nExecStart=/bin/true\n"
    (directory / deploy.NAMES[0]).write_text(original)
    backup = tmp_path / "backup-one"
    with pytest.raises(ValueError, match="--replace"):
        deploy.change("install", directory, units, backup, manager)
    assert not backup.exists()
    deploy.change("install", directory, units, backup, manager, replace=True)
    assert deploy.owned(deploy.read_units(directory))
    assert (backup / "backup.json").stat().st_mode & 0o777 == 0o600
    with pytest.raises(ValueError, match="--replace"):
        deploy.change("install", directory, units, tmp_path / "backup-two", manager)
    deploy.change("rollback", directory, units, backup, manager)
    assert (directory / deploy.NAMES[0]).read_text() == original
    assert not (directory / deploy.NAMES[1]).exists()
    deploy.change("install", directory, units, tmp_path / "install-two", manager, replace=True)
    runtime = tmp_path / "database-untouched.sqlite3"
    runtime.write_bytes(b"private synthetic database")
    deploy.change("uninstall", directory, units, tmp_path / "uninstall", manager)
    assert all(v is None for v in deploy.read_units(directory).values())
    assert runtime.read_bytes() == b"private synthetic database"
    deploy.change("rollback", directory, units, tmp_path / "uninstall", manager)
    assert deploy.owned(deploy.read_units(directory))
    assert all(call == ("daemon-reload",) for call in manager.calls)


@pytest.mark.parametrize("kind", ["changed", "symlink", "active", "enabled", "backup_exists"])
def test_refuses_unsafe_change(deployment, tmp_path, kind):
    directory, units, manager = deployment
    deploy.change("install", directory, units, tmp_path / "initial", manager)
    target = directory / deploy.NAMES[0]
    if kind == "changed":
        target.write_text(target.read_text() + "# user change\n")
    elif kind == "symlink":
        target.unlink()
        target.symlink_to(tmp_path / "unrelated")
    elif kind == "active":
        manager.active = "active"
    elif kind == "enabled":
        manager.enabled = "enabled"
    else:
        (tmp_path / "new-backup").mkdir()
    before = target.read_bytes() if kind != "symlink" else None
    with pytest.raises((ValueError, OSError)):
        deploy.change("uninstall", directory, units, tmp_path / "new-backup", manager)
    if before is not None:
        assert target.read_bytes() == before
    assert len(manager.calls) == 1


def test_reload_failure_restores_files_and_preserves_backup(deployment, tmp_path):
    directory, units, manager = deployment
    manager.fail = 1
    with pytest.raises(ValueError, match="trả file"):
        deploy.change("install", directory, units, tmp_path / "backup", manager)
    assert all(v is None for v in deploy.read_units(directory).values())
    assert (tmp_path / "backup/backup.json").exists()
    assert len(manager.calls) == 2


def test_rollback_refuses_new_manual_changes(deployment, tmp_path):
    directory, units, manager = deployment
    deploy.change("install", directory, units, tmp_path / "backup", manager)
    target = directory / deploy.NAMES[0]
    target.write_text(target.read_text() + "# manual change\n")
    with pytest.raises(ValueError, match="đã đổi"):
        deploy.change("rollback", directory, units, tmp_path / "backup", manager)
    assert target.read_text().endswith("# manual change\n")


@pytest.mark.parametrize("kind", ["dropin", "foreign", "masked", "unreachable", "xdg"])
def test_real_manager_boundary_without_manager_mutations(tmp_path, monkeypatch, kind):
    directory = tmp_path / "units"
    directory.mkdir()
    if kind == "dropin":
        drop = directory / "backupctl-.service.d"
        drop.mkdir()
        (drop / "override.conf").write_text("[Service]\n")

    def run(command, **kwargs):
        if command[0] == "systemd-analyze":
            return SimpleNamespace(stdout=str(directory if kind != "xdg" else tmp_path) + "\n")
        assert command[:3] == ["systemctl", "--user", "show"]
        return SimpleNamespace(
            returncode=1 if kind == "unreachable" else 0,
            stdout="LoadState="
            + ("masked" if kind == "masked" else "loaded")
            + "\nFragmentPath="
            + ("/usr/lib/systemd/user/foreign.service" if kind == "foreign" else "")
            + "\n",
        )

    monkeypatch.setattr(deploy.subprocess, "run", run)
    with pytest.raises(ValueError):
        deploy.Manager().inspect(directory)


def test_runtime_inspection_read_only_and_detects_running(database, settings, tmp_path):
    # Database fixture chỉ ghi /tmp. Công cụ không tạo worker.lock khi chưa có.
    from app.migrations import migrate
    from app.security import create_admin

    migrate(database)
    create_admin(database, "existing", "synthetic-password", "synthetic-password")
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen()
        settings = settings.model_copy(
            update={"origin": f"http://127.0.0.1:{server.getsockname()[1]}"}
        )
        before = settings.database_path.read_bytes()
        status = deploy.runtime_status(settings)
        assert status["port_busy"] and not status["worker_lease_held"]
        assert not (settings.runtime_dir / "worker.lock").exists()
        assert settings.database_path.read_bytes() == before
        lock = settings.runtime_dir / "worker.lock"
        fd = os.open(lock, os.O_CREAT | os.O_RDWR, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            assert deploy.runtime_status(settings)["worker_lease_held"]
        finally:
            os.close(fd)
    missing = settings.model_copy(update={"database_path": tmp_path / "missing.sqlite3"})
    with pytest.raises(OSError):
        deploy.runtime_status(missing)
    assert not missing.database_path.exists()


def test_file_settings_ignore_conflicting_environment(settings, monkeypatch):
    monkeypatch.setenv("BACKUPWEB_RUNTIME_DIR", "/should-not-use")
    monkeypatch.setenv("BACKUPWEB_ALLOW_AI_ANALYSIS", "true")
    parsed = deploy.FileSettings(**settings.model_dump())
    assert parsed.runtime_dir == settings.runtime_dir
    assert not parsed.allow_ai_analysis


def test_read_settings_permissions_and_no_secret_read(database, settings, tmp_path, monkeypatch):
    home = deploy.pwd.getpwuid(os.getuid()).pw_dir
    settings = settings.model_copy(
        update={"account_home": deploy.Path(home), "allow_backup_jobs": True}
    )
    settings.backup_config.write_text("{}")
    filename = tmp_path / "settings.json"
    filename.write_text(settings.model_dump_json())
    filename.chmod(0o600)
    assert deploy.read_settings(filename).account_home == deploy.Path(home)
    filename.chmod(0o644)
    with pytest.raises(ValueError, match="quyền"):
        deploy.read_settings(filename)
    filename.chmod(0o600)
    settings = settings.model_copy(update={"account_home": tmp_path / "different-home"})
    filename.write_text(settings.model_dump_json())
    with pytest.raises(ValueError, match="account_home"):
        deploy.read_settings(filename)


@pytest.mark.parametrize(
    "blocker", ["port_busy", "worker_lease_held", "pending_jobs", "ai_running_before_deadline"]
)
def test_cli_handoff_checks_prevent_install(settings, tmp_path, monkeypatch, capsys, blocker):
    status = {
        "port_busy": False,
        "worker_lease_held": False,
        "pending_jobs": {},
        "ai_running_before_deadline": 0,
    }
    status[blocker] = {"backup_jobs": 1} if blocker == "pending_jobs" else True
    manager = Manager()
    monkeypatch.setattr(deploy, "read_settings", lambda path: settings)
    monkeypatch.setattr(deploy, "runtime_status", lambda settings: status)
    monkeypatch.setattr(deploy, "Manager", lambda: manager)
    filename = tmp_path / "settings.json"
    assert (
        deploy.main(
            ["install", "--settings", str(filename), "--backup-dir", str(tmp_path / "backup")]
        )
        == 65
    )
    assert "Đợi job xong" in capsys.readouterr().err
    assert not (settings.account_home / ".config").exists()
    assert manager.calls == []


def test_preview_does_not_install_even_when_terminal_processes_running(
    settings, tmp_path, monkeypatch, capsys
):
    manager = Manager()
    monkeypatch.setattr(deploy, "read_settings", lambda path: settings)
    monkeypatch.setattr(
        deploy,
        "runtime_status",
        lambda settings: {
            "port_busy": True,
            "worker_lease_held": True,
            "pending_jobs": {},
            "ai_running_before_deadline": 0,
        },
    )
    monkeypatch.setattr(deploy, "Manager", lambda: manager)
    filename = tmp_path / "settings with space.json"
    output = tmp_path / "preview only"
    assert deploy.main(["preview", "--settings", str(filename), "--output", str(output)]) == 0
    assert json.loads(capsys.readouterr().out)["runtime"]["worker_lease_held"]
    assert all((output / name).exists() for name in deploy.NAMES)
    assert not (settings.account_home / ".config").exists()
    assert manager.calls == []


@pytest.mark.parametrize("value", ["relative/path", "/tmp/bad\nname", "/tmp/bad\x00name"])
def test_invalid_paths(value):
    with pytest.raises(ValueError):
        deploy.safe_path(value)


def test_help_and_invalid_arguments_do_not_echo_secret(capsys):
    with pytest.raises(SystemExit) as help_exit:
        deploy.main(["--help"])
    assert help_exit.value.code == 0
    with pytest.raises(SystemExit) as bad_exit:
        deploy.main(["--arbitrary=DO_NOT_ECHO_SECRET"])
    assert bad_exit.value.code == 64
    assert "DO_NOT_ECHO_SECRET" not in capsys.readouterr().err
