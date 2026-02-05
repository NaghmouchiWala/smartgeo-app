from __future__ import annotations

import os


def get_env() -> str:
    return os.getenv("ENV", "development").strip().lower()


def is_prod_env() -> bool:
    return get_env() in ("prod", "production")
