import os  # ← Ligne 1
from pathlib import Path
from dotenv import load_dotenv

ENV_PATH = Path(__file__).resolve().parents[1] / ".env"  # backend/.env
load_dotenv(dotenv_path=ENV_PATH)

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exception_handlers import (
    http_exception_handler as fastapi_http_exception_handler,
)
from fastapi.exception_handlers import (
    request_validation_exception_handler as fastapi_request_validation_exception_handler,
)
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


from app.services.mongo import close_client, get_primary_status, ping
from app.services.indexes import ensure_indexes
from app.services.utils import get_logger
from app.services.env import is_prod_env
from app.middleware.rate_limit import close_redis, get_redis
from app.middleware.request_id import RequestIdMiddleware
from app.api.pages import router as pages_router
from app.api.features import router as features_router
from app.api.audit import router as audit_router
from app.api.actions import router as actions_router
from app.api.gsc import router as gsc_router
from app.api.auth import router as auth_router
from app.api.projects import router as projects_router


logger = get_logger(__name__)



@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    if ping():
        ensure_indexes()
    else:
        logger.warning("Mongo down, skipping ensure_indexes")
    
    # Initialize Redis connection
    try:
        await get_redis()
        logger.info("✅ Redis rate limiter ready")
    except Exception as e:
        logger.warning(f"⚠️ Redis unavailable, rate limiting disabled: {e}")

    yield
    
    # Shutdown
    await close_redis()
    close_client()


app = FastAPI(
    title="1Click SEO API",
    lifespan=lifespan,
)

# ✅ CORS (Front Next.js -> Backend FastAPI)
# Read allowed origins from environment variable (comma-separated)
_allowed_origins_env = os.getenv("ALLOWED_ORIGINS", "")
if _allowed_origins_env:
    origins = [origin.strip() for origin in _allowed_origins_env.split(",")]
else:
    # Default for development
    origins = [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:8000",
        "http://127.0.0.1:8000",
    ]

logger.info(f"CORS allowed origins: {origins}")

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],  # Includes OPTIONS for preflight
    allow_headers=["*"],
)

# Request ID + logging correlation (outermost)
# Note: in Starlette/FastAPI the last middleware added is the most "external".
app.add_middleware(RequestIdMiddleware)

# Routers
app.include_router(auth_router)
app.include_router(projects_router)
app.include_router(pages_router)
app.include_router(features_router)
app.include_router(audit_router)
app.include_router(actions_router)
app.include_router(gsc_router)


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException):
    rid = getattr(request.state, "request_id", None)
    resp = await fastapi_http_exception_handler(request, exc)
    if rid:
        resp.headers["X-Request-Id"] = rid
    return resp


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    rid = getattr(request.state, "request_id", None)
    resp = await fastapi_request_validation_exception_handler(request, exc)
    if rid:
        resp.headers["X-Request-Id"] = rid
    return resp


if is_prod_env():

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception):
        rid = getattr(request.state, "request_id", None)
        logger.exception("Unhandled exception", extra={"request_id": rid})
        resp = JSONResponse({"detail": "Internal Server Error"}, status_code=500)
        if rid:
            resp.headers["X-Request-Id"] = rid
        return resp


@app.get("/health")
async def health():
    """Health check endpoint with service status."""
    # Check Redis
    redis_status = "ok"
    try:
        r = await get_redis()
        await r.ping()
    except Exception:
        redis_status = "down"

    mongo_primary = get_primary_status()
    
    return {
        "status": "ok",
        "mongo": "ok" if ping() else "down",
        "mongo_primary": bool(mongo_primary.get("ok") and mongo_primary.get("is_primary")),
        "mongo_set": mongo_primary.get("set_name"),
        "redis": redis_status,
    }
