import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.database import Database  # noqa: E402
from app.main import create_app  # noqa: E402
from app.security import create_admin  # noqa: E402
from app.settings import Settings  # noqa: E402

PASSWORD = "synthetic-password-only"
ORIGIN = "http://127.0.0.1:8000"


@pytest.fixture
def settings(tmp_path):
    return Settings(
        account_home=tmp_path / "account",
        backup_config=tmp_path / "backup-config.json",
        backup_state=tmp_path / "backup-state/backupctl",
        runtime_dir=tmp_path / "web-runtime",
        origin=ORIGIN,
    )


@pytest.fixture
def database(settings):
    db = Database(settings)
    db.initialize()
    yield db
    db.close()


@pytest.fixture
def client(settings, database):
    create_admin(database, "admin", PASSWORD, PASSWORD)
    with TestClient(create_app(settings), base_url=ORIGIN) as test_client:
        yield test_client


def login(client, *, username="admin", password=PASSWORD):
    csrf = client.get("/api/auth/csrf").json()["csrf_token"]
    return client.post(
        "/api/auth/login",
        json={"username": username, "password": password},
        headers={"Origin": ORIGIN, "X-CSRF-Token": csrf},
    )
