from __future__ import annotations

import os
import sys
import uuid
from pathlib import Path
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from pymongo import MongoClient
from pymongo.errors import PyMongoError

# Ensure `backend/` is on sys.path so `import app.*` works even if pytest changes cwd.
BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))


TEST_ENV = {
    "ENV": "development",
    "JWT_SECRET_KEY": "test-secret-for-jwt-hs256-local-tests",
    "MONGO_URI": "mongodb://root:rootpassword@localhost:27017/?authSource=admin&replicaSet=rs0",
    "MONGO_DB": f"smartgeo_test_{uuid.uuid4().hex}",
    "ALLOWED_ORIGINS": "http://localhost:3000,http://127.0.0.1:3000",
    "AUTH_ENFORCE_EMAIL_VERIFICATION": "0",
    # Intentionally invalid to make rate limiter fail-open in dev during tests.
    "REDIS_URL": "redis://localhost:6390/0",
    # Keep integration tests deterministic unless a test explicitly enables worker behavior.
    "CRAWL_WORKER_ENABLED": "0",
    "GSC_SYNC_WORKER_ENABLED": "0",
    "MEASUREMENT_WORKER_ENABLED": "0",
}

# Apply the shared test env before pytest imports the test modules.
for _key, _value in TEST_ENV.items():
    os.environ[_key] = _value


@pytest.fixture(scope="session")
def test_env() -> Iterator[dict[str, str]]:
    """
    Configure environment variables for tests BEFORE importing the FastAPI app.

    - Uses a unique DB per test session.
    - Disables Redis rate limiting by pointing to an invalid port (ENV=development => fail-open).
    """
    yield TEST_ENV

    # Cleanup: drop the test database
    client: MongoClient | None = None
    try:
        client = MongoClient(TEST_ENV["MONGO_URI"], serverSelectionTimeoutMS=2000)
        client.drop_database(TEST_ENV["MONGO_DB"])
    except PyMongoError:
        # If Mongo is unavailable during teardown (e.g. Docker stopped), don't error the test run.
        pass
    finally:
        if client is not None:
            client.close()


@pytest.fixture()
def client(test_env: dict[str, str]) -> Iterator[TestClient]:
    # Import after env is set so dotenv doesn't override test settings.
    from app.main import app

    with TestClient(app) as c:
        yield c


@pytest.fixture()
def anyio_backend() -> str:
    # Lock anyio tests to asyncio to avoid environment-dependent parametrization (e.g. trio installed).
    return "asyncio"
