import hashlib
import json
import os
import subprocess
from pathlib import Path

import pytest

from app.settings import PROJECT_ROOT, Settings


@pytest.mark.integration
def test_prepare_demo_durable_and_isolated(tmp_path):
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    env = {**os.environ, "HOME": str(fake_home)}
    script = PROJECT_ROOT / "scripts/prepare-web-demo.sh"
    paths = []
    for allow_jobs in (False, False, True):
        result = subprocess.run(
            ["bash", str(script), *(["--allow-backup-jobs"] if allow_jobs else [])],
            capture_output=True,
            text=True,
            env=env,
            check=True,
            timeout=60,
        )
        filename = next(
            line.removeprefix("Settings: ")
            for line in result.stdout.splitlines()
            if line.startswith("Settings: ")
        )
        settings = Settings(**json.loads(Path(filename).read_text()))
        assert settings.allow_backup_jobs is allow_jobs
        assert settings.backup_config.is_relative_to(fake_home)
        assert not settings.backup_config.is_relative_to(PROJECT_ROOT)
        assert not settings.database_path.exists()  # No existing account touched, none created.
        assert Path(filename).stat().st_mode & 0o777 == 0o600
        config = json.loads(settings.backup_config.read_text())
        assert len(config["sources"]) == 2 and any(" " in p for p in config["sources"])
        assert Path(config["password_file"]).stat().st_mode & 0o777 == 0o600
        snapshots = subprocess.run(
            [
                "bash",
                str(PROJECT_ROOT / "backupctl.sh"),
                "--config",
                str(settings.backup_config),
                "snapshots",
                "--json",
            ],
            env={**env, "XDG_STATE_HOME": str(settings.backup_state.parent)},
            check=True,
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert len(json.loads(snapshots.stdout)) == 2
        paths.append(settings.backup_config)
        assert "create-admin" in result.stdout and "serve" in result.stdout
        if len(paths) == 1:
            original = hashlib.sha256(settings.backup_config.read_bytes()).digest()
    assert paths[0] != paths[1]
    assert hashlib.sha256(paths[0].read_bytes()).digest() == original
    failed = subprocess.run(
        ["bash", str(script), "--base-dir", str(PROJECT_ROOT / "demo")],
        env=env,
        capture_output=True,
        text=True,
        timeout=5,
    )
    assert failed.returncode == 65
