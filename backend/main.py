"""
LookIn — Student Attendance Management System (Backend)
=======================================================
FastAPI application entrypoint.

Run with:
    uvicorn main:app --reload --host 0.0.0.0 --port 8000
"""

import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.security import HTTPBearer
from fastapi.staticfiles import StaticFiles

from config import settings
from routes.admin import router as admin_router
from routes.attendance import router as attendance_router
from routes.auth import router as auth_router
from routes.enroll import router as enroll_router
from utils.auth import AdminAuthMiddleware, error_response, is_configured
from utils.csv_handler import initialize_csv
from utils.storage import StorageError

logger = logging.getLogger("lookin")


@asynccontextmanager
async def lifespan(application: FastAPI):
    """
    Startup / shutdown lifecycle hook.
    Ensures all required data files and directories exist
    before the first request.
    """
    # ── Startup ──
    settings.data_path.mkdir(parents=True, exist_ok=True)
    settings.unknown_faces_dir.mkdir(parents=True, exist_ok=True)
    settings.temp_video_dir.mkdir(parents=True, exist_ok=True)
    initialize_csv()
    if not is_configured():
        logger.warning(
            "Admin login is not set up, so admin routes are closed. Set "
            "ADMIN_USERNAME, ADMIN_PASSWORD (12+ characters) and "
            "AUTH_SECRET (32+ characters)."
        )
    yield
    # ── Shutdown ── (nothing to clean up for now)


app = FastAPI(
    title="LookIn — Attendance System API",
    description="Computer-vision-powered student attendance management.",
    version="0.1.0",
    lifespan=lifespan,
)

# ── Admin login check ──
# Added before CORS so that CORS wraps it: browser preflight requests are
# answered first, and 401 responses still carry the CORS headers.
app.add_middleware(AdminAuthMiddleware)

# ── CORS (allow configured origins + Vercel deployment) ──
allowed_origins = [
    origin.strip()
    for origin in settings.cors_origins.split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Errors: always {"success", "error", "detail"}, the shape the frontend reads ──
@app.exception_handler(StorageError)
async def storage_error_handler(request: Request, exc: StorageError):
    return error_response(503, "Storage unavailable", str(exc))


@app.exception_handler(HTTPException)
async def api_error_handler(request: Request, exc: HTTPException):
    """Send an ErrorResponse as it is, not nested inside another "detail"."""
    if isinstance(exc.detail, dict) and "error" in exc.detail:
        return JSONResponse(exc.detail, exc.status_code, headers=exc.headers)
    return await http_exception_handler(request, exc)


# ── Static Files: serve unknown face crops to the frontend ──
# Ensure the directory exists before mounting (StaticFiles checks at init time,
# which is before the lifespan creates it on a fresh installation).
settings.unknown_faces_dir.mkdir(parents=True, exist_ok=True)

app.mount(
    "/static/unknown_faces",
    StaticFiles(directory=str(settings.unknown_faces_dir)),
    name="unknown_faces",
)

# ── Register Routers ──
# The middleware does the checking. This only adds the "Authorize" button to /docs.
docs_auth = [Depends(HTTPBearer(auto_error=False))]
app.include_router(auth_router, prefix="/api")
app.include_router(enroll_router, prefix="/api", dependencies=docs_auth)
app.include_router(attendance_router, prefix="/api", dependencies=docs_auth)
app.include_router(admin_router, prefix="/api", dependencies=docs_auth)


@app.get("/", tags=["Health"])
async def health_check():
    """Simple health-check endpoint."""
    return {"success": True, "message": "LookIn API is running."}
