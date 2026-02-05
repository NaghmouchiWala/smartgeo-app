from __future__ import annotations

import uuid

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.types import ASGIApp

from app.services.log_context import set_project_id, set_request_id, set_user_id


class RequestIdMiddleware(BaseHTTPMiddleware):
    """
    Adds `X-Request-Id` header and stores request context in contextvars for logging.

    - Accepts inbound X-Request-Id if present (useful behind proxies).
    - Otherwise generates a UUID4.
    """

    def __init__(self, app: ASGIApp, header_name: str = "X-Request-Id") -> None:
        super().__init__(app)
        self.header_name = header_name

    async def dispatch(self, request: Request, call_next):
        rid = request.headers.get(self.header_name)
        if rid:
            rid = rid.strip()
            # Basic sanitization: prevent huge/untrusted header values from polluting logs.
            if len(rid) > 64:
                rid = rid[:64]
        else:
            rid = str(uuid.uuid4())

        set_request_id(rid)
        # Reset per-request fields; auth/project deps may set them later.
        set_user_id(None)
        set_project_id(None)
        request.state.request_id = rid

        try:
            response = await call_next(request)
            response.headers[self.header_name] = rid
            return response
        finally:
            # Avoid leaking context to other requests in the same event loop.
            set_request_id(None)
            set_user_id(None)
            set_project_id(None)
