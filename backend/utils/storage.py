"""
Cloud Storage Abstraction Layer
================================
Provides a unified interface for reading and writing persistent data.

When SUPABASE_URL + SUPABASE_SERVICE_KEY are set (production on Render),
all data is stored in Supabase Storage so it survives container restarts.

When those env vars are absent (local development), all data falls back
to the local filesystem — zero config required for dev.

When Supabase is configured but cannot be reached, reading or saving student
and attendance data raises ``StorageError``. It must never look like "no data
yet": the next save would then overwrite everything that is stored.

Supabase bucket layout:
    lookin-data/          (private bucket)
        biometrics.json   — student face encodings
        attendance.csv    — attendance log
    unknown-faces/        (private bucket, opened with links that expire)
        *.jpg             — cropped unknown-face images
"""

from __future__ import annotations

import io
import json
import logging
import os
import threading
from pathlib import Path
from typing import Optional

import pandas as pd

logger = logging.getLogger("storage")

_LOOKIN_BUCKET = "lookin-data"
_BIOMETRICS_KEY = "biometrics.json"
_ATTENDANCE_KEY = "attendance.csv"
_FACES_BUCKET = "unknown-faces"
_PHOTO_LINK_SECONDS = 3600
_MAX_PHOTOS = 1000  # Supabase returns only 100 files unless asked for more

_CSV_COLUMNS = ["student_id", "student_name", "division", "date", "time", "status"]

# Every change loads the whole file, edits it and saves it back. Hold the lock
# for all three steps, or two changes at the same time can undo each other.
biometrics_lock = threading.Lock()
attendance_lock = threading.Lock()


class StorageError(Exception):
    """Stored data could not be read or saved."""


# ──────────────────────────────────────────────
#  Lazy Supabase client (created once per process)
# ──────────────────────────────────────────────

_supabase_client = None
_client_initialised = False


def _get_supabase():
    """
    Return an authenticated Supabase client if env vars are configured.
    Returns None in local-dev mode (no Supabase vars set).
    """
    global _supabase_client, _client_initialised

    if _client_initialised:
        return _supabase_client

    from config import settings  # deferred to avoid circular import at module level

    url = settings.supabase_url.strip()
    key = settings.supabase_service_key.strip()

    if not url or not key:
        logger.info("Supabase not configured — using local filesystem storage.")
        _client_initialised = True
        return None

    try:
        from supabase import create_client

        _supabase_client = create_client(url, key)
        _client_initialised = True
        logger.info("Supabase storage client initialised.")
    except Exception as exc:
        logger.error("Failed to create Supabase client: %s", exc)
        raise StorageError("Could not connect to cloud storage.") from exc

    return _supabase_client


def _download(client, key: str) -> Optional[bytes]:
    """Return a file from the private bucket, or None if it was never saved."""
    try:
        return client.storage.from_(_LOOKIN_BUCKET).download(key)
    except Exception as exc:
        if "object not found" in str(exc).lower():
            return None
        logger.error("Supabase download of %s failed: %s", key, exc)
        raise StorageError("Could not read from cloud storage. Try again.") from exc


def _upload(client, key: str, content: bytes, content_type: str) -> None:
    """Save a file to the private bucket."""
    try:
        client.storage.from_(_LOOKIN_BUCKET).upload(
            key, content, {"content-type": content_type, "upsert": "true"}
        )
    except Exception as exc:
        logger.error("Supabase upload of %s failed: %s", key, exc)
        raise StorageError(
            "Could not save to cloud storage. Check whether the change is "
            "there before trying again."
        ) from exc


def _write_local(path: Path, content: bytes) -> None:
    """Replace a local file in one step, so a crash cannot leave half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_name(path.name + ".tmp")
    temp_path.write_bytes(content)
    os.replace(temp_path, path)


# ──────────────────────────────────────────────
#  Biometrics JSON
# ──────────────────────────────────────────────


def load_biometrics_raw() -> dict:
    """
    Load the raw biometrics dict.
    Returns an empty dict if the file does not exist yet.
    Raises StorageError if Supabase cannot be read.
    """
    client = _get_supabase()

    if client:
        raw = _download(client, _BIOMETRICS_KEY)
        return {} if raw is None else json.loads(raw.decode("utf-8"))

    # ── Local filesystem fallback ─────────────────
    from config import settings

    path = settings.biometrics_path
    if not path.exists() or path.stat().st_size == 0:
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def find_student_id(biometrics: dict, student_id: str) -> str:
    """Return the stored ID that matches, ignoring case and outer spaces."""
    wanted = student_id.strip().upper()
    return next((key for key in biometrics if key.upper() == wanted), wanted)


def save_biometrics_raw(data: dict) -> None:
    """Persist the raw biometrics dict."""
    encoded = json.dumps(data, indent=2, default=str).encode("utf-8")

    client = _get_supabase()

    if client:
        _upload(client, _BIOMETRICS_KEY, encoded, "application/json")
        return

    # ── Local filesystem fallback ─────────────────
    from config import settings

    _write_local(settings.biometrics_path, encoded)


# ──────────────────────────────────────────────
#  Attendance CSV
# ──────────────────────────────────────────────


def load_attendance_df() -> pd.DataFrame:
    """
    Load the full attendance CSV.
    Returns an empty DataFrame with correct columns if the file does not exist.
    Raises StorageError if Supabase cannot be read.
    """
    client = _get_supabase()

    if client:
        raw = _download(client, _ATTENDANCE_KEY)
        if raw is None:
            return pd.DataFrame(columns=_CSV_COLUMNS)
        return pd.read_csv(io.BytesIO(raw), dtype=str)

    # ── Local filesystem fallback ─────────────────
    from config import settings

    path = settings.attendance_csv_path
    if not path.exists() or path.stat().st_size == 0:
        return pd.DataFrame(columns=_CSV_COLUMNS)
    return pd.read_csv(path, dtype=str)


def save_attendance_df(df: pd.DataFrame) -> None:
    """Persist the full attendance DataFrame."""
    csv_bytes = df.to_csv(index=False).encode("utf-8")

    client = _get_supabase()

    if client:
        _upload(client, _ATTENDANCE_KEY, csv_bytes, "text/csv")
        return

    # ── Local filesystem fallback ─────────────────
    from config import settings

    _write_local(settings.attendance_csv_path, csv_bytes)


# ──────────────────────────────────────────────
#  Unknown Face Images
# ──────────────────────────────────────────────


def save_unknown_face_image(filename: str, jpeg_bytes: bytes) -> None:
    """Save a cropped unknown-face JPEG."""
    client = _get_supabase()

    if client:
        try:
            client.storage.from_(_FACES_BUCKET).upload(
                filename,
                jpeg_bytes,
                {"content-type": "image/jpeg", "upsert": "true"},
            )
            return
        except Exception as exc:
            logger.error("Supabase face image upload failed: %s", exc)
            raise StorageError("Could not save the photo to cloud storage.") from exc

    # ── Local filesystem fallback ─────────────────
    from config import settings

    out_path = settings.unknown_faces_dir / filename
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(jpeg_bytes)


def list_unknown_face_images() -> list:
    """
    List all unknown face images stored in Supabase or on local disk.

    Returns a list of ``{"filename": str, "image_url": str}`` dicts,
    sorted by filename (chronological order since filenames include timestamps).
    Supabase links expire after an hour, so they also work for a private bucket.
    """
    client = _get_supabase()

    if client:
        try:
            bucket = client.storage.from_(_FACES_BUCKET)
            files = bucket.list(
                options={
                    "limit": _MAX_PHOTOS,
                    "sortBy": {"column": "name", "order": "desc"},
                }
            )
            allowed = {".jpg", ".jpeg", ".png"}
            names = sorted(
                entry["name"]
                for entry in files
                if Path(entry["name"]).suffix.lower() in allowed
            )
            if not names:
                return []
            links = bucket.create_signed_urls(names, _PHOTO_LINK_SECONDS)
            return [
                {"filename": name, "image_url": link["signedURL"]}
                for name, link in zip(names, links)
                if link["signedURL"]
            ]
        except Exception as exc:
            logger.error("Supabase face list failed: %s", exc)
            raise StorageError("Could not read from cloud storage. Try again.") from exc

    # ── Local filesystem fallback ─────────────────
    from config import settings

    faces_dir = settings.unknown_faces_dir
    if not faces_dir.exists():
        return []

    allowed = {".jpg", ".jpeg", ".png", ".bmp"}
    results = []
    for f in sorted(faces_dir.iterdir()):
        if f.is_file() and f.suffix.lower() in allowed:
            results.append(
                {"filename": f.name, "image_url": f"/static/unknown_faces/{f.name}"}
            )
    return results
