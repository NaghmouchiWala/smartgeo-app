# backend/app/services/utils.py
"""
Centralized utilities: logging, validation helpers.
DRY approach to avoid repeated try/except patterns.
"""
from __future__ import annotations

import logging
from typing import Optional

from bson import ObjectId
from bson.errors import InvalidId


# --- Logging setup ---
# Use __name__ for module-level loggers in other files:
#   logger = logging.getLogger(__name__)
# This root logger configures format for the whole app.

def get_logger(name: str) -> logging.Logger:
    """
    Get a configured logger for a module.
    Usage: logger = get_logger(__name__)
    """
    logger = logging.getLogger(name)
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter(
            "[%(asctime)s] [%(levelname)s] [%(name)s] %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        ))
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
    return logger


# --- ObjectId validation ---

class InvalidObjectIdError(ValueError):
    """Raised when a string is not a valid MongoDB ObjectId."""
    pass


def validate_object_id(value: str, field_name: str = "id") -> ObjectId:
    """
    Validate and convert a string to ObjectId.
    Raises InvalidObjectIdError with a clear message if invalid.
    
    Usage:
        oid = validate_object_id(page_id, "page_id")
    """
    if not value:
        raise InvalidObjectIdError(f"Invalid {field_name}: cannot be empty")
    try:
        return ObjectId(value)
    except (InvalidId, TypeError) as e:
        raise InvalidObjectIdError(f"Invalid {field_name}: {value}") from e


def is_valid_object_id(value: Optional[str]) -> bool:
    """
    Check if a string is a valid ObjectId without raising.
    """
    if not value:
        return False
    try:
        ObjectId(value)
        return True
    except (InvalidId, TypeError):
        return False
