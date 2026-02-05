from __future__ import annotations

from fastapi import HTTPException, status

from app.services.pages import get_page_access_info_by_id
from app.services.projects import ensure_user_has_access
from app.services.utils import InvalidObjectIdError


def get_page_and_assert_user_access(*, user_id: str, page_id: str) -> dict:
    """
    Load a page by id and assert that the given user can access its project.

    This is used by page_id-based endpoints (features/audit/gsc) to guarantee
    multi-tenant isolation even when the underlying collections are keyed by page_id.
    """
    try:
        page = get_page_access_info_by_id(page_id)
    except InvalidObjectIdError:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid page id")

    if page is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Page not found")

    project_id = page.get("project_id")
    if not project_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Page has no project association",
        )

    ensure_user_has_access(user_id, project_id)
    return page
