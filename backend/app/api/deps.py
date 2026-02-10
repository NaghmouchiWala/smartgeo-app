from __future__ import annotations

from fastapi import Depends
from fastapi import Request

from app.middleware.rate_limit import get_client_ip
from app.middleware.rate_limit import rate_limit_oauth_callback_ip
from app.middleware.rate_limit import rate_limit_api
from app.services.auth import get_current_user


async def rate_limit_current_user(current_user: dict = Depends(get_current_user)) -> int:
    """
    Global per-user rate limiting for authenticated endpoints.
    Uses free tier limits until plans are persisted on users/projects.
    """
    user_plan = current_user.get("plan", "free")
    return await rate_limit_api(current_user["id"], user_plan)


async def rate_limit_oauth_callback(request: Request) -> int:
    ip = get_client_ip(request)
    return await rate_limit_oauth_callback_ip(ip)
