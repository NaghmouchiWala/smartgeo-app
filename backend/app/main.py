import os
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.exception_handlers import http_exception_handler as fastapi_http_exception_handler
from fastapi.exception_handlers import request_validation_exception_handler as fastapi_request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.actions import router as actions_router
from app.api.audit import router as audit_router
from app.api.auth import router as auth_router
from app.api.collector import router as collector_router
from app.api.crawl_jobs import router as crawl_jobs_router
from app.api.cms import router as cms_router
from app.api.dashboard import router as dashboard_router
from app.api.executions import router as executions_router
from app.api.features import router as features_router
from app.api.geo import router as geo_router
from app.api.google_auth import router as google_auth_router
from app.api.gsc import router as gsc_router
from app.api.onboarding import router as onboarding_router
from app.api.pages import router as pages_router
from app.api.projects import router as projects_router
from app.middleware.rate_limit import close_redis, get_redis
from app.middleware.request_id import RequestIdMiddleware
from app.services.crawl_worker import start_crawl_worker, stop_crawl_worker
from app.services.env import is_prod_env
from app.services.execution_engine import ExecutionEngine
from app.services.schedule_runner import start_schedule_runner, stop_schedule_runner
from app.services.indexes import ensure_indexes
from app.services.mongo import close_client, get_primary_status, ping
from app.services.utils import get_logger


ENV_PATH = Path(__file__).resolve().parents[1] / ".env"
load_dotenv(dotenv_path=ENV_PATH)

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    if ping():
        ensure_indexes()
        try:
            ExecutionEngine.cleanup_zombie_executions()
        except Exception as exc:  # noqa: BLE001
            logger.warning("Execution zombie cleanup failed on startup: %s", exc)
    else:
        logger.warning("Mongo down, skipping ensure_indexes")

    try:
        await get_redis()
        logger.info("Redis rate limiter ready")
    except Exception as exc:  # noqa: BLE001
        logger.warning("Redis unavailable, rate limiting disabled: %s", exc)

    try:
        await start_crawl_worker()
    except Exception as exc:  # noqa: BLE001
        logger.warning("Crawl worker startup failed: %s", exc)

    try:
        await start_schedule_runner()
    except Exception as exc:  # noqa: BLE001
        logger.warning("Schedule runner startup failed: %s", exc)

    yield

    await stop_schedule_runner()
    await stop_crawl_worker()
    await close_redis()
    close_client()


app = FastAPI(title="1Click SEO API", lifespan=lifespan)

_allowed_origins_env = os.getenv("ALLOWED_ORIGINS", "")
if _allowed_origins_env:
    origins = [origin.strip() for origin in _allowed_origins_env.split(",")]
else:
    origins = [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:8000",
        "http://127.0.0.1:8000",
    ]

logger.info("CORS allowed origins: %s", origins)

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(RequestIdMiddleware)

app.include_router(auth_router)
app.include_router(projects_router)
app.include_router(pages_router)
app.include_router(features_router)
app.include_router(audit_router)
app.include_router(actions_router)
app.include_router(gsc_router)
app.include_router(crawl_jobs_router)
app.include_router(onboarding_router)
app.include_router(dashboard_router)
app.include_router(geo_router)
app.include_router(google_auth_router)
app.include_router(cms_router)
app.include_router(executions_router)
app.include_router(collector_router)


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
