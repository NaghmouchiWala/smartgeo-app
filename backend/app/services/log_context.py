from __future__ import annotations

import contextvars
import logging
from typing import Optional


request_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar("request_id", default=None)
user_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar("user_id", default=None)
project_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar("project_id", default=None)


def set_request_id(request_id: str | None) -> None:
    request_id_var.set(request_id)


def get_request_id() -> Optional[str]:
    return request_id_var.get()


def set_user_id(user_id: str | None) -> None:
    user_id_var.set(user_id)


def get_user_id() -> Optional[str]:
    return user_id_var.get()


def set_project_id(project_id: str | None) -> None:
    project_id_var.set(project_id)


def get_project_id() -> Optional[str]:
    return project_id_var.get()


class ContextFilter(logging.Filter):
    """
    Inject request-scoped context into log records.
    Ensures formatting never fails even when no request context exists.
    """

    def filter(self, record: logging.LogRecord) -> bool:  # noqa: A003 (filter is API name)
        if getattr(record, "request_id", None) in (None, "", "-"):
            record.request_id = get_request_id() or "-"
        if getattr(record, "user_id", None) in (None, "", "-"):
            record.user_id = get_user_id() or "-"
        if getattr(record, "project_id", None) in (None, "", "-"):
            record.project_id = get_project_id() or "-"
        return True
