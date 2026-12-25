"""
Admin Authentication
====================
Protects the API with an admin login.

- ``POST /api/auth/login`` checks the username and password on the server and
  returns a signed token that expires.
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
import time
from typing import Optional
from urllib.parse import parse_qs, urlencode

from starlette.datastructures import Headers
from starlette.responses import JSONResponse

from config import settings

MIN_PASSWORD_LENGTH = 12
MIN_SECRET_LENGTH = 32
PHOTO_LINK_SECONDS = 60 * 60
PHOTO_PATH_PREFIX = "/static/unknown_faces/"

# Students log in with their ID only, so the two student lookups stay open.
PUBLIC_ROUTES = [
    ("GET", re.compile(r"/")),
    ("GET", re.compile(r"/docs|/docs/oauth2-redirect|/redoc|/openapi\.json")),
    ("POST", re.compile(r"/api/auth/login")),
    ("GET", re.compile(r"/api/enroll/verify/[^/]+")),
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


def create_admin_token() -> tuple[str, int]:
    """Return a signed admin token and its expiry time (Unix seconds)."""
    expires_at = int(time.time()) + settings.admin_session_hours * 3600
    payload = base64.urlsafe_b64encode(
        json.dumps({"role": "admin", "exp": expires_at}).encode()
    ).decode()
    return f"{payload}.{_sign('session', payload)}", expires_at


def is_valid_admin_token(token: str) -> bool:
    """Check the signature first, then the expiry time."""
    payload, separator, signature = token.partition(".")
    if not separator or not hmac.compare_digest(
        signature.encode(), _sign("session", payload).encode()
    ):
        return False
    claims = json.loads(base64.urlsafe_b64decode(payload))
    return claims["role"] == "admin" and claims["exp"] > time.time()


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
        503,
        "Admin login is not set up",
        "Admin login is not set up on the server yet.",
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
