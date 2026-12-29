"""Shared fixtures. Every test uses a temporary data folder and made-up logins."""

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from config import settings  # noqa: E402

USERNAME = "test-admin"
PASSWORD = "made-up-test-password"


@pytest.fixture
def client(tmp_path, monkeypatch):
    # An absolute data_dir replaces the default folder next to config.py.
    monkeypatch.setattr(settings, "data_dir", str(tmp_path))
    monkeypatch.setattr(settings, "supabase_url", "")
    monkeypatch.setattr(settings, "admin_username", USERNAME)
    monkeypatch.setattr(settings, "admin_password", PASSWORD)
    monkeypatch.setattr(settings, "auth_secret", "s" * 32)

    import main
    from routes import auth
    from utils import storage

    monkeypatch.setattr(storage, "_supabase_client", None)
    monkeypatch.setattr(storage, "_client_initialised", False)

    monkeypatch.setattr(auth, "FAILED_LOGIN_DELAY_SECONDS", 0)
    for route in main.app.routes:
        if getattr(route, "name", "") == "unknown_faces":
            faces_dir = tmp_path / "unknown_faces"
            faces_dir.mkdir(exist_ok=True)
            monkeypatch.setattr(route.app, "directory", str(faces_dir))
            monkeypatch.setattr(route.app, "all_directories", [str(faces_dir)])

    with TestClient(main.app) as test_client:
        yield test_client


@pytest.fixture
def admin_headers(client):
    response = client.post(
        "/api/auth/login", json={"username": USERNAME, "password": PASSWORD}
    )
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['token']}"}
