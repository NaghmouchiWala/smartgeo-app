from __future__ import annotations

from datetime import datetime
from typing import Any


def isoify(obj: Any) -> Any:
    """
    Recursively convert datetime objects to ISO strings.
    """
    if isinstance(obj, datetime):
        return obj.isoformat()
    if isinstance(obj, list):
        return [isoify(x) for x in obj]
    if isinstance(obj, dict):
        return {k: isoify(v) for k, v in obj.items()}
    return obj
