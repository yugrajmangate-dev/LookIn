"""A storage failure must stop the change, never wipe what is already stored."""

import io
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import numpy as np
import pytest

from config import settings
from routes import attendance, enroll
from utils import storage

FACES = "biometrics.json"
ATTENDANCE = "attendance.csv"


class FakeBucket:
    """Stands in for the Supabase client and its private bucket."""

    def __init__(self):
        self.files = {}
        self.fail_download = self.fail_upload = False
        self.delay = 0
        self.storage = SimpleNamespace(from_=lambda name: self)

    def download(self, key):
        time.sleep(self.delay)
        if self.fail_download:
            raise RuntimeError("503 Service Unavailable")
        if key not in self.files:
            raise RuntimeError("{'statusCode': 404, 'message': Object not found}")
        return self.files[key]

    def upload(self, key, content, options):
        time.sleep(self.delay)
        if self.fail_upload:
            raise RuntimeError("timed out")
        self.files[key] = content


def student(student_id):
    return {
        "student_id": student_id,
        "student_name": f"Test {student_id}",
        "graduation_year": 2020,
        "encodings": [],
    }


@pytest.fixture
def bucket(client, monkeypatch):
    fake = FakeBucket()
    fake.files[FACES] = json.dumps(
        {student_id: student(student_id) for student_id in ("CS2401", "CS2402")}
    ).encode()
    fake.files[ATTENDANCE] = (
        b"student_id,student_name,division,date,time,status\n"
        b"CS2401,Test CS2401,A,2026-01-05,09:00:00,present\n"
    )
    monkeypatch.setattr(storage, "_supabase_client", fake)
    monkeypatch.setattr(storage, "_client_initialised", True)

    async def one_face(image):
        return [np.zeros(128)]

    monkeypatch.setattr(enroll, "_extract_face_encodings", one_face)
    return fake


def enroll_student(client, headers):
    return client.post(
        "/api/enroll/",
        headers=headers,
        data={"student_id": "CS2403", "student_name": "New Student"},
        files={"images": ("face.jpg", io.BytesIO(b"x"), "image/jpeg")},
    )


def set_pin(client, headers, student_id="CS2401"):
    return client.put(
        f"/api/enroll/{student_id}/pin", headers=headers, json={"pin": "482913"}
    )


def delete_student(client, headers):
    return client.delete("/api/enroll/CS2401", headers=headers)


def clean_up_alumni(client, headers):
    return client.post(
        "/api/admin/alumni-cleanup",
        headers=headers,
        json={"graduation_year_cutoff": 2020},
    )


def mark_present(client, headers):
    return client.post(
        "/api/attendance/manual-override",
        headers=headers,
        json={
            "student_id": "CS2402",
            "student_name": "Test CS2402",
            "date": "2026-01-06",
            "status": "present",
        },
    )


CHANGES = [enroll_student, set_pin, delete_student, clean_up_alumni, mark_present]


@pytest.mark.parametrize("change", CHANGES)
@pytest.mark.parametrize("failure", ["fail_download", "fail_upload"])
def test_failed_storage_changes_nothing(
    client, admin_headers, bucket, change, failure
):
    before = dict(bucket.files)
    setattr(bucket, failure, True)

    response = change(client, admin_headers)

    assert response.status_code in (500, 503)
    assert "cloud storage" in response.json()["detail"]
    assert bucket.files == before
    assert not settings.biometrics_path.exists()  # no hidden copy on local disk


@pytest.mark.parametrize("change", CHANGES)
def test_changes_are_saved_when_storage_works(client, admin_headers, bucket, change):
    before = dict(bucket.files)
    assert change(client, admin_headers).status_code == 200
    assert bucket.files != before


def test_first_enrolment_works_with_an_empty_bucket(client, admin_headers, bucket):
    bucket.files.clear()
    assert enroll_student(client, admin_headers).status_code == 200
    assert mark_present(client, admin_headers).status_code == 200
    assert list(json.loads(bucket.files[FACES])) == ["CS2403"]
    assert b"CS2402" in bucket.files[ATTENDANCE]


def test_damaged_file_is_not_treated_as_empty(client, admin_headers, bucket):
    bucket.files[FACES] = b'{"CS2401": '
    assert enroll_student(client, admin_headers).status_code == 500
    assert bucket.files[FACES] == b'{"CS2401": '


def test_reading_pages_say_that_storage_is_down(client, admin_headers, bucket):
    bucket.fail_download = True
    login = client.post(
        "/api/auth/student-login", json={"student_id": "CS2401", "pin": "482913"}
    )
    export = client.get("/api/attendance/export-csv", headers=admin_headers)
    for response in (login, export):
        assert response.status_code == 503
        assert response.json()["error"] == "Storage unavailable"


def test_changes_at_the_same_time_are_all_kept(client, admin_headers, bucket):
    bucket.delay = 0.25
    with ThreadPoolExecutor() as pool:
        jobs = [
            pool.submit(set_pin, client, admin_headers, student_id)
            for student_id in ("CS2401", "CS2402")
        ]
        time.sleep(0.15)  # both PIN changes are now loading or waiting
        jobs.append(pool.submit(enroll_student, client, admin_headers))
    assert [job.result().status_code for job in jobs] == [200, 200, 200]

    saved = json.loads(bucket.files[FACES])
    assert set(saved) == {"CS2401", "CS2402", "CS2403"}
    assert saved["CS2401"]["pin_hash"] and saved["CS2402"]["pin_hash"]


def test_failed_connection_does_not_switch_to_local_disk(client, monkeypatch):
    def refuse(url, key):
        raise RuntimeError("bad key")

    monkeypatch.setitem(sys.modules, "supabase", SimpleNamespace(create_client=refuse))
    monkeypatch.setattr(settings, "supabase_url", "https://example.invalid")
    monkeypatch.setattr(settings, "supabase_service_key", "made-up")
    monkeypatch.setattr(storage, "_client_initialised", False)
    for _ in range(2):  # the second call must not fall back either
        with pytest.raises(storage.StorageError):
            storage.save_biometrics_raw({})


def test_crash_during_a_local_save_keeps_the_old_file(client, monkeypatch):
    storage.save_biometrics_raw({"CS2401": student("CS2401")})

    def crash(source, target):
        raise OSError("disk full")

    monkeypatch.setattr(storage.os, "replace", crash)
    with pytest.raises(OSError):
        storage.save_biometrics_raw({})
    assert list(storage.load_biometrics_raw()) == ["CS2401"]


def test_video_is_deleted_when_processing_cannot_start(client, bucket, tmp_path):
    bucket.fail_download = True
    video = tmp_path / "class.mp4"
    video.write_bytes(b"x")
    attendance._run_and_track("job-1", str(video))
    assert not video.exists()
    assert attendance._load_jobs()["job-1"]["status"] == "failed"


def test_errors_are_not_nested(client, admin_headers):
    response = client.delete("/api/enroll/NOBODY", headers=admin_headers)
    assert response.status_code == 404
    assert response.json() == {
        "success": False,
        "error": "Student not found",
        "detail": "No student with ID 'NOBODY' is enrolled.",
    }


def test_unknown_face_photos_use_expiring_links(client, admin_headers, bucket):
    def list_files(options):
        assert options["limit"] == 1000
        return [{"name": "unknown_2.jpg"}, {"name": "unknown_1.jpg"}, {"name": ".x"}]

    def sign(names, seconds):
        assert seconds == 3600
        return [{"signedURL": f"https://example.invalid/{n}?token=t"} for n in names]

    bucket.list, bucket.create_signed_urls = list_files, sign
    response = client.get("/api/attendance/unknown-faces", headers=admin_headers)
    assert [face["image_url"] for face in response.json()["faces"]] == [
        "https://example.invalid/unknown_1.jpg?token=t",
        "https://example.invalid/unknown_2.jpg?token=t",
    ]


def test_unknown_student_is_not_given_a_made_up_record(client, admin_headers, bucket):
    response = client.get("/api/attendance/student/CS2455", headers=admin_headers)
    assert response.status_code == 404
