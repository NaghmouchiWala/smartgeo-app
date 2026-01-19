from pathlib import Path
from dotenv import load_dotenv

ENV_PATH = Path(__file__).resolve().parents[1] / ".env"  # backend/.env
load_dotenv(dotenv_path=ENV_PATH)

from contextlib import asynccontextmanager

from fastapi import FastAPI
from app.services.mongo import ping, close_client
from app.api.pages import router as pages_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    if ping():
        from app.services.indexes import ensure_indexes
        ensure_indexes()
    else:
        print("[mongo] Mongo down, skipping ensure_indexes")

    yield
    close_client()


app = FastAPI(
    title="SEO Optimizer API",
    lifespan=lifespan,
)

app.include_router(pages_router)

@app.get("/health")
def health():
    return {
        "status": "ok",
        "mongo": "ok" if ping() else "down",
    }
