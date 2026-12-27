"""
Authentication
==============
Protects the API with an admin login and a student login.

- ``POST /api/auth/login`` checks the admin username and password and returns a
  signed token that expires.
- ``POST /api/auth/student-login`` checks a roll number and PIN. That token only
  opens the attendance history of the same student.
- ``AdminAuthMiddleware`` rejects every request that has no valid token, except
  the few routes listed in ``PUBLIC_ROUTES``. A new route is therefore protected
  by default. Running as middleware also means an upload is refused before its
  body is read.
- ``<img>`` tags cannot send a token, so unknown-face photos use links that are
  signed and expire.

If the login settings are missing or too short, all admin routes stay closed.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import secrets
import threading
import time
from typing import Optional
from urllib.parse import parse_qs, urlencode

from starlette.datastructures import Headers
from starlette.responses import JSONResponse

from config import settings

MIN_PASSWORD_LENGTH = 12
MIN_SECRET_LENGTH = 32
PHOTO_LINK_SECONDS = 60 * 60
MAX_PIN_ATTEMPTS = 5
PIN_LOCK_SECONDS = 15 * 60
PHOTO_PATH_PREFIX = "/static/unknown_faces/"

# The attendance history route is listed because it accepts two kinds of token.
# It checks them itself with ``may_view_student``.
PUBLIC_ROUTES = [
    ("GET", re.compile(r"/")),
    ("GET", re.compile(r"/docs|/docs/oauth2-redirect|/redoc|/openapi\.json")),
    ("POST", re.compile(r"/api/auth/login")),
    ("POST", re.compile(r"/api/auth/student-login")),
    ("GET", re.compile(r"/api/attendance/student/[^/]+")),
]


def is_configured() -> bool:
    """Return True when the admin login settings are present and long enough."""
    return (
        bool(settings.admin_username.strip())
        and len(settings.admin_password) >= MIN_PASSWORD_LENGTH
        and len(settings.auth_secret) >= MIN_SECRET_LENGTH
    )


def check_credentials(username: str, password: str) -> bool:
    """Compare the login details without leaking timing information."""
    expected_username = settings.admin_username.strip().lower()
    username_ok = hmac.compare_digest(
        username.strip().lower().encode(), expected_username.encode()
    )
    password_ok = hmac.compare_digest(
        password.encode(), settings.admin_password.encode()
    )
    return username_ok and password_ok


def _sign(purpose: str, message: str) -> str:
    # The password is part of the key, so changing it ends every open session.
    key = f"{settings.auth_secret}:{settings.admin_password}".encode()
    return hmac.new(key, f"{purpose}:{message}".encode(), hashlib.sha256).hexdigest()


def _create_token(claims: dict) -> tuple[str, int]:
    """Return a signed token and its expiry time (Unix seconds)."""
    expires_at = int(time.time()) + settings.admin_session_hours * 3600
    payload = base64.urlsafe_b64encode(
        json.dumps({**claims, "exp": expires_at}).encode()
    ).decode()
    return f"{payload}.{_sign('session', payload)}", expires_at


def _read_token(token: str) -> Optional[dict]:
    """Return the claims of a valid token. Checks the signature before the content."""
    # Without a secret the signature could be guessed, so accept nothing.
    if not is_configured():
        return None
    payload, separator, signature = token.partition(".")
    if not separator or not hmac.compare_digest(
        signature.encode(), _sign("session", payload).encode()
    ):
        return None
    claims = json.loads(base64.urlsafe_b64decode(payload))
    return claims if claims["exp"] > time.time() else None


def create_admin_token() -> tuple[str, int]:
    return _create_token({"role": "admin"})


def is_valid_admin_token(token: str) -> bool:
    claims = _read_token(token)
    return claims is not None and claims["role"] == "admin"


# ──────────────────────────────────────────────
#  Student PINs
# ──────────────────────────────────────────────

_pin_attempts: dict[str, tuple[int, float]] = {}
_pin_attempts_lock = threading.Lock()


def _scrypt(pin: str, salt: bytes) -> str:
    return hashlib.scrypt(pin.encode(), salt=salt, n=2**14, r=8, p=1).hex()


def hash_pin(pin: str) -> str:
    """Return a salted hash, so the PIN itself is never stored."""
    salt = secrets.token_bytes(16)
    return f"{salt.hex()}${_scrypt(pin, salt)}"


def check_pin(pin: str, pin_hash: Optional[str]) -> bool:
    """Check a PIN. Does the same work when the student has no PIN."""
    salt, _, expected = (pin_hash or f"{'00' * 16}$").partition("$")
    return hmac.compare_digest(_scrypt(pin, bytes.fromhex(salt)), expected)


def start_pin_attempt(student_id: str) -> bool:
    """Count one attempt. Return False when this student is locked for now."""
    now = time.time()
    with _pin_attempts_lock:
        for key, (_, started) in list(_pin_attempts.items()):
            if now - started > PIN_LOCK_SECONDS:
                del _pin_attempts[key]
        count, started = _pin_attempts.get(student_id, (0, now))
        if count >= MAX_PIN_ATTEMPTS:
            return False
        _pin_attempts[student_id] = (count + 1, started)
        return True


def clear_pin_attempts(student_id: str) -> None:
    with _pin_attempts_lock:
        _pin_attempts.pop(student_id, None)


def _pin_mark(pin_hash: str) -> str:
    # Ties a session to the current PIN, so a new PIN ends the old session.
    return hashlib.sha256(pin_hash.encode()).hexdigest()[:16]


def create_student_token(student_id: str, pin_hash: str) -> tuple[str, int]:
    return _create_token(
        {"role": "student", "sub": student_id, "pin": _pin_mark(pin_hash)}
    )


def may_view_student(
    authorization: Optional[str], student_id: str, pin_hash: Optional[str]
) -> bool:
    """Allow the admin, or the student whose record this is."""
    claims = _read_token(_bearer_token(authorization))
    if claims is None:
        return False
    if claims["role"] == "admin":
        return True
    return (
        pin_hash is not None
        and claims["sub"] == student_id
        and claims["pin"] == _pin_mark(pin_hash)
    )


def sign_photo_path(path: str) -> str:
    """Add an expiring signature to a local unknown-face photo path."""
    expires = str(int(time.time()) + PHOTO_LINK_SECONDS)
    query = urlencode(
        {"expires": expires, "signature": _sign("photo", f"{path}:{expires}")}
    )
    return f"{path}?{query}"


def _is_valid_photo_link(path: str, query_string: str) -> bool:
    if not path.startswith(PHOTO_PATH_PREFIX):
        return False
    query = parse_qs(query_string)
    expires = query.get("expires", [""])[0]
    signature = query.get("signature", [""])[0]
    if not hmac.compare_digest(
        signature.encode(), _sign("photo", f"{path}:{expires}").encode()
    ):
        return False
    return int(expires) > time.time()


def _bearer_token(authorization: Optional[str]) -> str:
    scheme, _, token = (authorization or "").partition(" ")
    return token.strip() if scheme.lower() == "bearer" else ""


def error_response(status_code: int, error: str, detail: str) -> JSONResponse:
    """Build an error in the shape the frontend reads."""
    headers = {"WWW-Authenticate": "Bearer"} if status_code == 401 else None
    return JSONResponse(
        {"success": False, "error": error, "detail": detail},
        status_code=status_code,
        headers=headers,
    )


def not_configured_response() -> JSONResponse:
    return error_response(
        503, "Login is not set up", "Login is not set up on the server yet."
    )


class AdminAuthMiddleware:
    """Require an admin token on every route that is not explicitly public."""

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http" or self._is_public(scope):
            await self.app(scope, receive, send)
            return

        if not is_configured():
            await not_configured_response()(scope, receive, send)
            return

        token = _bearer_token(Headers(scope=scope).get("authorization"))
        if is_valid_admin_token(token) or (
            scope["method"] == "GET"
            and _is_valid_photo_link(
                scope["path"], scope["query_string"].decode("latin-1")
            )
        ):
            await self.app(scope, receive, send)
            return

        await error_response(
            401, "Login required", "Please log in as admin to continue."
        )(scope, receive, send)

    @staticmethod
    def _is_public(scope) -> bool:
        return any(
            scope["method"] == method and pattern.fullmatch(scope["path"])
            for method, pattern in PUBLIC_ROUTES
        )
