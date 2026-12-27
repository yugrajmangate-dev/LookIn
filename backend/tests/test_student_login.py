"""Student PIN login."""

import json
import time

import pytest

from config import settings
from utils import auth

PIN = "482913"


@pytest.fixture(autouse=True)
def students(client):
    auth._pin_attempts.clear()
    settings.biometrics_path.write_text(
        json.dumps(
            {
                student_id: {
                    "student_id": student_id,
                    "student_name": f"Test {student_id}",
                    "division": "A",
                    "encodings": [],
                }
                # The last one was enrolled in lower case.
                for student_id in ("CS2401", "CS2402", "cs2403")
            }
        )
    )


def set_pin(client, admin_headers, student_id="CS2401", pin=PIN):
    return client.put(
        f"/api/enroll/{student_id}/pin", json={"pin": pin}, headers=admin_headers
    )


def login(client, student_id="CS2401", pin=PIN):
    return client.post(
        "/api/auth/student-login", json={"student_id": student_id, "pin": pin}
    )


def bearer(response):
    return {"Authorization": f"Bearer {response.json()['token']}"}


def history(client, headers=None, student_id="CS2401"):
    return client.get(f"/api/attendance/student/{student_id}", headers=headers)


def test_student_sees_only_their_own_attendance(client, admin_headers):
    for student_id in ("CS2401", "CS2402"):
        assert set_pin(client, admin_headers, student_id).status_code == 200
        client.post(
            "/api/attendance/manual-override",
            headers=admin_headers,
            json={
                "student_id": student_id,
                "student_name": f"Test {student_id}",
                "date": "2026-01-05",
                "status": "present",
            },
        )
    response = login(client, " cs2401 ")
    assert response.json()["student_name"] == "Test CS2401"
    student = bearer(response)

    assert history(client, student).json()["present_count"] == 1
    assert history(client, student, "CS2402").status_code == 401
    assert client.get("/api/enroll/list", headers=student).status_code == 401
    assert set_pin(client, student).status_code == 401


def test_history_needs_a_login(client, admin_headers):
    assert history(client).status_code == 401
    assert history(client, {"Authorization": "Bearer not.valid"}).status_code == 401
    assert history(client, admin_headers).status_code == 200


def test_id_enrolled_in_lower_case_can_log_in(client, admin_headers):
    set_pin(client, admin_headers, "cs2403")
    response = login(client, "CS2403")
    assert response.status_code == 200
    assert history(client, bearer(response), "CS2403").status_code == 200


@pytest.mark.parametrize("student_id", ["CS2401", "CS2402", "CS2490", "nobody"])
def test_wrong_pin_no_pin_and_unknown_student_look_the_same(
    client, admin_headers, student_id
):
    set_pin(client, admin_headers, "CS2401")
    response = login(client, student_id, "000000")
    assert response.status_code == 401
    assert response.json()["detail"].startswith("Wrong roll number or PIN.")


def test_five_wrong_pins_lock_only_that_student(client, admin_headers, monkeypatch):
    set_pin(client, admin_headers, "CS2401")
    set_pin(client, admin_headers, "CS2402")
    for _ in range(auth.MAX_PIN_ATTEMPTS):
        assert login(client, pin="000000").status_code == 401
    assert login(client).status_code == 429
    assert login(client, "cs2401 ").status_code == 429
    assert login(client, "CS2402").status_code == 200

    later = time.time() + auth.PIN_LOCK_SECONDS + 1
    monkeypatch.setattr(auth.time, "time", lambda: later)
    assert login(client).status_code == 200


def test_new_pin_unlocks_and_ends_the_old_session(client, admin_headers):
    set_pin(client, admin_headers)
    old_session = bearer(login(client))
    for _ in range(auth.MAX_PIN_ATTEMPTS + 1):
        login(client, pin="000000")

    set_pin(client, admin_headers, pin="735190")
    assert login(client).status_code == 401
    assert login(client, pin="735190").status_code == 200
    assert history(client, old_session).status_code == 401


def test_pin_is_hashed_hidden_and_kept(client, admin_headers):
    set_pin(client, admin_headers)
    saved = settings.biometrics_path.read_text()
    assert PIN not in saved

    listing = client.get("/api/enroll/list", headers=admin_headers)
    assert "pin_hash" not in listing.text
    has_pin = {s["student_id"]: s["has_pin"] for s in listing.json()["students"]}
    assert has_pin == {"CS2401": True, "CS2402": False, "cs2403": False}

    # Removing another student rewrites the file and must keep this PIN.
    client.delete("/api/enroll/CS2402", headers=admin_headers)
    assert login(client).status_code == 200


@pytest.mark.parametrize("pin", ["", "12345", "1234567", "12345a", "١٢٣٤٥٦"])
def test_pin_must_be_six_digits(client, admin_headers, pin):
    assert set_pin(client, admin_headers, pin=pin).status_code == 422


def test_pin_for_unknown_student_is_404(client, admin_headers):
    assert set_pin(client, admin_headers, "CS2499").status_code == 404


def test_no_session_is_accepted_without_a_secret(client, admin_headers, monkeypatch):
    set_pin(client, admin_headers)
    monkeypatch.setattr(settings, "auth_secret", "")
    stored = json.loads(settings.biometrics_path.read_text())["CS2401"]["pin_hash"]
    forged, _ = auth.create_student_token("CS2401", stored)
    assert history(client, {"Authorization": f"Bearer {forged}"}).status_code == 401
    assert login(client).status_code == 503
