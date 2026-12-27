"""
Auth Router
===========

Endpoints:
    POST /login         — Check the admin login and return a session token.
    POST /student-login — Check a roll number and PIN and return a session token.
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter

from models.schemas import (
    AdminLoginRequest,
    AdminLoginResponse,
    ErrorResponse,
    StudentLoginRequest,
    StudentLoginResponse,
)
from utils.auth import (
    check_credentials,
    check_pin,
    clear_pin_attempts,
    create_admin_token,
    create_student_token,
    error_response,
    is_configured,
    not_configured_response,
    start_pin_attempt,
)
from utils.storage import find_student_id, load_biometrics_raw

router = APIRouter(prefix="/auth", tags=["Auth"])

FAILED_LOGIN_DELAY_SECONDS = 1


@router.post(
    "/login",
    response_model=AdminLoginResponse,
    responses={401: {"model": ErrorResponse}, 503: {"model": ErrorResponse}},
    summary="Log in as admin",
)
async def login(payload: AdminLoginRequest):
    """Return a signed token when the username and password are correct."""
    if not is_configured():
        return not_configured_response()

    if not check_credentials(payload.username, payload.password):
        await asyncio.sleep(FAILED_LOGIN_DELAY_SECONDS)
        return error_response(
            401, "Login failed", "Invalid username or password."
        )

    token, expires_at = create_admin_token()
    return AdminLoginResponse(token=token, expires_at=expires_at)


# A plain ``def``: FastAPI runs it in a worker thread, so checking the PIN hash
# does not hold up other requests.
@router.post(
    "/student-login",
    response_model=StudentLoginResponse,
    responses={
        401: {"model": ErrorResponse},
        429: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
    },
    summary="Log in as a student with roll number and PIN",
)
def student_login(payload: StudentLoginRequest):
    """Return a token that opens only this student's attendance history."""
    if not is_configured():
        return not_configured_response()

    attempt_key = payload.student_id.strip().upper()
    if not start_pin_attempt(attempt_key):
        return error_response(
            429,
            "Too many attempts",
            "Too many wrong PINs. Try again in 15 minutes or ask your admin.",
        )

    biometrics = load_biometrics_raw()
    student_id = find_student_id(biometrics, payload.student_id)
    student = biometrics.get(student_id, {})
    pin_hash = student.get("pin_hash")

    if not check_pin(payload.pin, pin_hash):
        return error_response(
            401,
            "Login failed",
            "Wrong roll number or PIN. Ask your admin if you do not have a PIN.",
        )

    clear_pin_attempts(attempt_key)
    token, expires_at = create_student_token(student_id, pin_hash)
    return StudentLoginResponse(
        token=token,
        expires_at=expires_at,
        student_id=student_id,
        student_name=student["student_name"],
        division=student.get("division"),
    )
