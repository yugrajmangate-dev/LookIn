"""Admin login and route protection."""

import json
import re
import time

import pytest

from config import settings
from conftest import PASSWORD, USERNAME
from main import app
from utils import auth

PUBLIC = {
    ("GET", "/"),
    ("POST", "/api/auth/login"),
    ("GET", "/api/enroll/verify/{student_id}"),
    ("GET", "/api/attendance/student/{student_id}"),
}


def _api_routes():
    """Read routes from the schema, so a newly added route is tested too."""
    return [
        (method.upper(), path)
        for path, methods in app.openapi()["paths"].items()
        for method in methods
    ]


PROTECTED = [route for route in _api_routes() if route not in PUBLIC]


def test_the_known_admin_routes_are_in_the_protected_list():
    assert len(PROTECTED) == 12
    assert ("DELETE", "/api/enroll/{student_id}") in PROTECTED
    assert ("POST", "/api/admin/alumni-cleanup") in PROTECTED


@pytest.mark.parametrize("method,path", PROTECTED)
def test_admin_routes_need_a_token(client, method, path):
    url = re.sub(r"\{[^}]+\}", "CS2401", path)
    assert client.request(method, url).status_code == 401
    bad = {"Authorization": "Bearer not.valid"}
    assert client.request(method, url, headers=bad).status_code == 401


def test_admin_routes_work_with_a_token(client, admin_headers):
    for path in (
        "/api/enroll/list",
        "/api/attendance/daily-roster",
        "/api/attendance/unknown-faces",
        "/api/attendance/export-csv",
    ):
        assert client.get(path, headers=admin_headers).status_code == 200


def test_student_lookups_stay_open(client):
    assert client.get("/").status_code == 200
    assert client.get("/api/enroll/verify/CS2401").json()["exists"] is True
    assert client.get("/api/attendance/student/CS2401").status_code == 200


def test_delete_without_login_keeps_the_student(client, admin_headers):
    record = {
        "student_id": "CS2401",
        "student_name": "Test Student",
        "encodings": [],
    }
    settings.biometrics_path.write_text(json.dumps({"CS2401": record}))

    assert client.delete("/api/enroll/CS2401").status_code == 401
    assert "CS2401" in json.loads(settings.biometrics_path.read_text())

    response = client.delete("/api/enroll/CS2401", headers=admin_headers)
    assert response.status_code == 200
    assert json.loads(settings.biometrics_path.read_text()) == {}


@pytest.mark.parametrize(
    "username,password",
    [(USERNAME, "wrong-password"), ("someone-else", PASSWORD), (USERNAME, "pässwörd")],
)
def test_wrong_login_is_rejected(client, username, password):
    response = client.post(
        "/api/auth/login", json={"username": username, "password": password}
    )
    assert response.status_code == 401
    assert "token" not in response.json()


def test_changed_or_expired_token_is_rejected(client, admin_headers, monkeypatch):
    token = admin_headers["Authorization"].split()[1]
    payload, signature = token.split(".")
    for bad in (f"{payload}x.{signature}", f"{payload}.{signature[:-1]}", payload, ""):
        headers = {"Authorization": f"Bearer {bad}"}
        assert client.get("/api/enroll/list", headers=headers).status_code == 401

    later = time.time() + settings.admin_session_hours * 3600 + 1
    monkeypatch.setattr(auth.time, "time", lambda: later)
    assert client.get("/api/enroll/list", headers=admin_headers).status_code == 401


def test_changing_the_password_ends_open_sessions(client, admin_headers, monkeypatch):
    monkeypatch.setattr(settings, "admin_password", "another-made-up-password")
    assert client.get("/api/enroll/list", headers=admin_headers).status_code == 401


@pytest.mark.parametrize(
    "name,value",
    [
        ("admin_username", ""),
        ("admin_password", ""),
        ("admin_password", "too-short"),
        ("auth_secret", ""),
    ],
)
def test_routes_stay_closed_when_login_is_not_set_up(client, monkeypatch, name, value):
    monkeypatch.setattr(settings, name, value)
    login = {"username": settings.admin_username or "x", "password": value or "x"}
    assert client.post("/api/auth/login", json=login).status_code == 503
    assert client.get("/api/enroll/list").status_code == 503
    assert client.get("/").status_code == 200


def test_photos_need_a_signed_link(client, admin_headers, monkeypatch):
    for name in ("unknown_20250610_143025_0.jpg", "unknown_20250610_143025_1.jpg"):
        (settings.unknown_faces_dir / name).write_bytes(b"photo")

    faces = client.get("/api/attendance/unknown-faces", headers=admin_headers).json()
    first, second = (face["image_url"] for face in faces["faces"])

    assert client.get(first).content == b"photo"
    assert client.get(first.split("?")[0]).status_code == 401
    # A signature for one photo must not open another photo.
    swapped = f"{second.split('?')[0]}?{first.split('?')[1]}"
    assert client.get(swapped).status_code == 401
    # A photo signature must not work as a login.
    assert client.get(f"/api/enroll/list?{first.split('?')[1]}").status_code == 401

    later = time.time() + auth.PHOTO_LINK_SECONDS + 1
    monkeypatch.setattr(auth.time, "time", lambda: later)
    assert client.get(first).status_code == 401


def test_browser_can_read_the_401_and_preflight_works(client):
    origin = "http://localhost:3000"
    response = client.get("/api/enroll/list", headers={"Origin": origin})
    assert response.status_code == 401
    assert response.headers["access-control-allow-origin"] == origin

    preflight = client.options(
        "/api/enroll/CS2401",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "DELETE",
            "Access-Control-Request-Headers": "authorization",
        },
    )
    assert preflight.status_code == 200
