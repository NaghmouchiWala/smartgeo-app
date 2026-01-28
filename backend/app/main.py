from pathlib import Path
from dotenv import load_dotenv

ENV_PATH = Path(__file__).resolve().parents[1] / ".env"  # backend/.env
load_dotenv(dotenv_path=ENV_PATH)

from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.services.mongo import ping, close_client
from app.services.indexes import ensure_indexes
from app.services.utils import get_logger
from app.api.pages import router as pages_router
from app.api.features import router as features_router
from app.api.audit import router as audit_router
from app.api.actions import router as actions_router


logger = get_logger(__name__)



@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    if ping():
        ensure_indexes()
    else:
        logger.warning("Mongo down, skipping ensure_indexes")

    yield
    close_client()


app = FastAPI(
    title="SEO Optimizer API",
    lifespan=lifespan,
)

# Routers
app.include_router(pages_router)
app.include_router(features_router)
app.include_router(audit_router)
app.include_router(actions_router)


@app.get("/health")
def health():
    return {
        "status": "ok",
        "mongo": "ok" if ping() else "down",
    }
