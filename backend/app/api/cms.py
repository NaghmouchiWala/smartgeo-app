from __future__ import annotations

from typing import Any
from urllib.parse import urlparse, urlunparse

from fastapi import APIRouter, Depends, HTTPException, Query
import httpx

from app.api.deps import rate_limit_current_user
from app.models.connections import (
    CmsConnectRequest,
    CmsMappingsResponse,
    CmsPreviewResponse,
    CmsStatusResponse,
    CmsSyncResponse,
)
from app.services.actions import list_actions
from app.services.auth import get_current_user
from app.services.cms_connections import (
    disconnect_cms_connection,
    get_cms_connection,
    get_cms_credentials,
    get_cms_mapping_by_page,
    list_cms_mappings,
    set_cms_sync_result,
    upsert_cms_connection,
    upsert_cms_mapping,
)
from app.services.cms_preview import generate_preview
from app.services.cms_wordpress import WordPressClient, WordPressComClient, is_wordpress_com_host
from app.services.mongo import get_db
from app.services.projects import ensure_user_has_access, normalize_base_url
from app.services.utils import normalize_url, validate_object_id


router = APIRouter(prefix="/projects/{project_id}/cms", tags=["cms"])


def _sanitize_cms_base_url(url: str) -> str:
    normalized = normalize_base_url(url)
    parsed = urlparse(normalized)
    cleaned_path = (parsed.path or "").rstrip("/")
    return urlunparse((parsed.scheme, parsed.netloc, cleaned_path, "", "", ""))


def _project_pages_map(project_id: str) -> dict[str, str]:
    validate_object_id(project_id, "project_id")
    db = get_db()
    out: dict[str, str] = {}
    for row in db["pages"].find({"project_id": project_id}, {"_id": 1, "url": 1}):
        normalized = normalize_url(str(row.get("url") or ""))
        if normalized:
            out[normalized] = str(row["_id"])
    return out


def _build_cms_client(*, base_url: str, username: str, app_password: str):
    if is_wordpress_com_host(base_url):
        return WordPressComClient(base_url=base_url, username=username, app_password=app_password)
    return WordPressClient(base_url=base_url, username=username, app_password=app_password)


def _extract_mapping_fields(resource: dict[str, Any], resource_type: str, *, base_url: str) -> dict[str, Any]:
    if is_wordpress_com_host(base_url):
        return WordPressComClient.extract_mapping_fields(resource, resource_type)
    return WordPressClient.extract_mapping_fields(resource, resource_type)


def _to_status_response(project_id: str) -> CmsStatusResponse:
    connection = get_cms_connection(project_id)
    if connection is None:
        return CmsStatusResponse(status="NOT_CONNECTED")
    return CmsStatusResponse(
        status=connection.get("status", "NOT_CONNECTED"),
        cms_type=connection.get("cms_type"),
        base_url=connection.get("base_url"),
        last_sync_at=connection.get("last_sync_at"),
        sync_error=connection.get("sync_error"),
        capabilities=connection.get("capabilities") or [],
    )


@router.post("/connect", response_model=CmsStatusResponse)
async def cms_connect(
    project_id: str,
    body: CmsConnectRequest,
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    ensure_user_has_access(current_user["id"], project_id)
    if body.cms_type.value != "wordpress":
        raise HTTPException(status_code=422, detail="Only wordpress is supported in Sprint 7")

    base_url = _sanitize_cms_base_url(body.base_url)
    client = _build_cms_client(base_url=base_url, username=body.username, app_password=body.app_password)
    try:
        health = await client.test_connection()
    except httpx.HTTPStatusError as exc:
        status_code = exc.response.status_code
        if status_code in (401, 403):
            message = "WordPress auth failed. Verify username and application password."
        elif status_code == 404:
            message = "WordPress API endpoint not found for this site. Verify the site URL and API availability."
        else:
            message = f"WordPress returned HTTP {status_code}."
        raise HTTPException(status_code=502, detail=message) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"WordPress network error: {type(exc).__name__}") from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"WordPress connection failed: {type(exc).__name__}") from exc

    upsert_cms_connection(
        project_id=project_id,
        user_id=current_user["id"],
        cms_type="wordpress",
        base_url=base_url,
        auth_method="wpcom_public_api" if is_wordpress_com_host(base_url) else "application_password",
        credentials={"username": body.username, "app_password": body.app_password},
        capabilities=health.get("capabilities") or [],
    )
    return _to_status_response(project_id)


@router.get("/status", response_model=CmsStatusResponse)
def cms_status(
    project_id: str,
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    ensure_user_has_access(current_user["id"], project_id)
    return _to_status_response(project_id)


@router.post("/sync", response_model=CmsSyncResponse)
async def cms_sync(
    project_id: str,
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    ensure_user_has_access(current_user["id"], project_id)
    connection = get_cms_connection(project_id)
    if connection is None or connection.get("status") == "DISCONNECTED":
        raise HTTPException(status_code=404, detail="CMS connection not found")

    credentials = get_cms_credentials(project_id)
    if credentials is None:
        raise HTTPException(status_code=422, detail="CMS credentials are missing")

    base_url = str(connection.get("base_url") or "")
    client = _build_cms_client(
        base_url=base_url,
        username=str(credentials.get("username") or ""),
        app_password=str(credentials.get("app_password") or ""),
    )

    pages_map = _project_pages_map(project_id)
    total_wp = 0
    matched = 0
    updated = 0
    unmatched = 0

    try:
        resources: list[tuple[str, dict[str, Any]]] = []
        posts_page = 1
        while True:
            posts, total_pages = await client.list_posts(page=posts_page)
            resources.extend(("post", row) for row in posts)
            if posts_page >= total_pages:
                break
            posts_page += 1

        pages_page = 1
        while True:
            wp_pages, total_pages = await client.list_pages(page=pages_page)
            resources.extend(("page", row) for row in wp_pages)
            if pages_page >= total_pages:
                break
            pages_page += 1

        total_wp = len(resources)
        for resource_type, resource in resources:
            mapping_fields = _extract_mapping_fields(resource, resource_type, base_url=base_url)
            resource_url = str(mapping_fields.get("url") or "")
            if not resource_url:
                unmatched += 1
                continue
            page_id = pages_map.get(normalize_url(resource_url))
            if not page_id:
                unmatched += 1
                continue
            matched += 1
            upsert_cms_mapping(project_id=project_id, page_id=page_id, mapping=mapping_fields, sync_status="SYNCED")
            updated += 1

        set_cms_sync_result(project_id=project_id, success=True)
        return CmsSyncResponse(total_wp=total_wp, matched=matched, updated=updated, unmatched=unmatched)
    except Exception as exc:  # noqa: BLE001
        set_cms_sync_result(project_id=project_id, success=False, sync_error=str(exc))
        raise HTTPException(status_code=502, detail=f"CMS sync failed: {type(exc).__name__}") from exc


@router.get("/mappings", response_model=CmsMappingsResponse)
def cms_mappings(
    project_id: str,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    ensure_user_has_access(current_user["id"], project_id)
    payload = list_cms_mappings(project_id=project_id, limit=limit, offset=offset)
    return CmsMappingsResponse(**payload)


@router.get("/preview/{page_id}", response_model=CmsPreviewResponse)
async def cms_preview(
    project_id: str,
    page_id: str,
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    ensure_user_has_access(current_user["id"], project_id)
    mapping = get_cms_mapping_by_page(project_id=project_id, page_id=page_id)
    if mapping is None:
        raise HTTPException(status_code=404, detail="No CMS mapping found for page")

    connection = get_cms_connection(project_id)
    credentials = get_cms_credentials(project_id)
    if connection is None or credentials is None:
        raise HTTPException(status_code=404, detail="CMS connection not found")

    base_url = str(connection.get("base_url") or "")
    client = _build_cms_client(
        base_url=base_url,
        username=str(credentials.get("username") or ""),
        app_password=str(credentials.get("app_password") or ""),
    )

    resource = await client.get_resource(
        resource_type=str(mapping.get("cms_resource_type") or "page"),
        resource_id=str(mapping.get("cms_resource_id") or ""),
    )
    approved_actions = list_actions(
        project_id=project_id,
        status="APPROVED",
        limit=1000,
        offset=0,
    )
    approved_for_page = [action for action in approved_actions if action.get("page_id") == page_id]
    preview = generate_preview(cms_current=resource, approved_actions=approved_for_page)
    preview["metadata"] = {
        "page_id": page_id,
        "cms_resource_type": mapping.get("cms_resource_type"),
        "cms_resource_id": mapping.get("cms_resource_id"),
    }
    return CmsPreviewResponse(**preview)


@router.delete("/disconnect")
def cms_disconnect(
    project_id: str,
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    ensure_user_has_access(current_user["id"], project_id)
    disconnect_cms_connection(project_id)
    return {"status": "DISCONNECTED"}
