from dotenv import load_dotenv
load_dotenv()

from contextlib import asynccontextmanager

from fastapi import FastAPI
from app.services.mongo import ping, close_client


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup (rien à faire ici pour l’instant)
    yield
    # Shutdown
    close_client()


app = FastAPI(
    title="SEO Optimizer API",
    lifespan=lifespan,
)


@app.get("/health")
def health():
    return {
        "status": "ok",
        "mongo": "ok" if ping() else "down",
    }
