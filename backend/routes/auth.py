"""
Auth Router
===========

Endpoints:
    POST /login — Check the admin login and return a session token.
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter

from models.schemas import AdminLoginRequest, AdminLoginResponse, ErrorResponse
from utils.auth import (
    check_credentials,
    create_admin_token,
    error_response,
    is_configured,
    not_configured_response,
)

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
