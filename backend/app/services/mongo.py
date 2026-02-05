# backend/app/services/mongo.py
from __future__ import annotations

import os
from typing import Optional

from pymongo import MongoClient
from pymongo.database import Database

from app.services.utils import get_logger


logger = get_logger(__name__)

# Defaults safe for local-first. Override with env vars.
DEFAULT_MONGO_URI = "mongodb://localhost:27017"
DEFAULT_DB_NAME = "seo_optimizer"

_client: Optional[MongoClient] = None


def get_client() -> MongoClient:
    """
    Singleton MongoClient.
    """
    global _client
    if _client is None:
        mongo_uri = os.getenv("MONGO_URI", DEFAULT_MONGO_URI)
        # serverSelectionTimeoutMS keeps failures fast when DB is down/misconfigured
        _client = MongoClient(mongo_uri, serverSelectionTimeoutMS=2000)
    return _client


def get_db() -> Database:
    """
    Returns the configured database instance.
    """
    db_name = os.getenv("MONGO_DB", DEFAULT_DB_NAME)
    return get_client()[db_name]


def ping() -> bool:
    """
    Quick connectivity check. Returns True if Mongo responds.
    """
    try:
        get_client().admin.command("ping")
        return True
    except Exception as e:
        logger.warning("Mongo ping failed: %s", e)
        return False


def get_primary_status() -> dict:
    """
    Return replica-set readiness information.

    This is used by /health to detect misconfigured replica sets (e.g. no PRIMARY),
    which breaks transactions and "readPreference=primary" behavior.
    """
    try:
        # "hello" is the modern isMaster. Works on MongoDB 5+.
        hello = get_client().admin.command({"hello": 1})
        is_primary = bool(
            hello.get("isWritablePrimary")
            or hello.get("ismaster")
            or hello.get("isMaster")
        )
        return {
            "ok": True,
            "is_primary": is_primary,
            "set_name": hello.get("setName"),
        }
    except Exception as e:
        return {
            "ok": False,
            "is_primary": False,
            "set_name": None,
            "error": str(e),
        }


def close_client() -> None:
    """
    Close client on shutdown.
    """
    global _client
    if _client is not None:
        _client.close()
        _client = None
