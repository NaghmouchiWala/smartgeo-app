"""
Projects API endpoints.

Sprint 4: Multi-project support with JWT protection.
"""
from __future__ import annotations

from datetime import datetime
from urllib.parse import urljoin

import httpx
from pydantic import BaseModel, Field
from fastapi import APIRouter, HTTPException, status, Depends

from app.services.projects import (
    create_project,
    list_projects_for_user,
    get_project,
    ensure_user_has_access,
    get_project_recommendation_config,
    update_project_recommendation_config,
)
from app.services.auth import get_current_user
from app.services.utils import get_logger
from app.services.utils import normalize_url
from app.services.ssrf import assert_safe_public_http_url
from app.middleware.rate_limit import rate_limit_bootstrap
from app.models.page import Page
from app.services.pages import create_page, get_page_by_url, DuplicateUrlError
from app.services.extractors.html_seo import extract_features
from app.services.features import upsert_features
from app.services.audit_engine import run_audit
from app.services.audits import upsert_audit
from app.services.actions import upsert_action_proposals


logger = get_logger(__name__)

router = APIRouter(prefix="/projects", tags=["projects"])


# ---------------------------------------------------------------------------
# Request/Response models
# ---------------------------------------------------------------------------
class CreateProjectRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    base_url: str = Field(..., min_length=1, max_length=500)


class ProjectResponse(BaseModel):
    id: str
    name: str
    base_url: str


class ProjectDetailResponse(ProjectResponse):
    owner_user_id: str
    recommendation_config: dict
    created_at: datetime
    updated_at: datetime


class RecommendationConfigRequest(BaseModel):
    enabled_action_types: list[str] = Field(default_factory=list)
    disabled_action_types: list[str] = Field(default_factory=list)
    custom_thresholds: dict[str, float] = Field(default_factory=dict)
    locale_preference: str | None = None
    suppression_strictness: str = Field(default="balanced")
    quotas: dict[str, int | None] = Field(default_factory=dict)
    autopilot: dict = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------
@router.post("", response_model=ProjectResponse, status_code=status.HTTP_201_CREATED)
def create_new_project(
    req: CreateProjectRequest,
    current_user: dict = Depends(get_current_user),
):
    """
    Create a new project for the authenticated user.
    
    Body:
        - name: Display name for the project/website
        - base_url: Root URL (e.g., example.com or https://example.com)
    
    Returns:
        Created project with id, name, base_url
    """
    try:
        project = create_project(
            owner_user_id=current_user["id"],
            name=req.name,
            base_url=req.base_url,
        )
    except ValueError as e:
        error_msg = str(e)
        # URL validation errors -> 422, duplicate errors -> 409
        if "already exists" in error_msg:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=error_msg,
            )
        else:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=error_msg,
            )
    
    logger.info(f"Project created: {project['name']} by user {current_user['id']}")
    
    # Return only what frontend expects
    return ProjectResponse(
        id=project["id"],
        name=project["name"],
        base_url=project["base_url"],
    )


@router.get("", response_model=list[ProjectResponse])
def list_my_projects(current_user: dict = Depends(get_current_user)):
    """
    Get all projects owned by the authenticated user.
    """
    projects = list_projects_for_user(current_user["id"])
    
    return [
        ProjectResponse(id=p["id"], name=p["name"], base_url=p["base_url"])
        for p in projects
    ]


@router.get("/{project_id}", response_model=ProjectDetailResponse)
def get_project_details(
    project_id: str,
    current_user: dict = Depends(get_current_user),
):
    """
    Get project details if user has access.
    
    Returns 403 if user doesn't own the project.
    Returns 404 if project doesn't exist.
    """
    # This will raise 403/404 if no access
    project = ensure_user_has_access(current_user["id"], project_id)
    
    return ProjectDetailResponse(
        id=project["id"],
        name=project["name"],
        base_url=project["base_url"],
        owner_user_id=project["owner_user_id"],
        recommendation_config=project.get("recommendation_config") or {},
        created_at=project["created_at"],
        updated_at=project["updated_at"],
    )


@router.get("/{project_id}/recommendation-config")
def get_recommendation_config(
    project_id: str,
    current_user: dict = Depends(get_current_user),
):
    ensure_user_has_access(current_user["id"], project_id)
    return get_project_recommendation_config(project_id)


@router.put("/{project_id}/recommendation-config")
def put_recommendation_config(
    project_id: str,
    body: RecommendationConfigRequest,
    current_user: dict = Depends(get_current_user),
):
    ensure_user_has_access(current_user["id"], project_id)
    return update_project_recommendation_config(project_id, body.model_dump())


# ---------------------------------------------------------------------------
# Bootstrap endpoint - initializes project with homepage data
# ---------------------------------------------------------------------------
class BootstrapResponse(BaseModel):
    """
    Bootstrap response with debug info for troubleshooting.
    """
    page_id: str
    url: str  # Normalized URL (stored in DB)
    score: int
    issues_count: int
    actions_count: int
    is_rebootstrap: bool = False  # True if page already existed
    # Debug info
    requested_url: str  # Original base_url from project
    fetched_url: str  # Final URL after redirects
    normalized_url: str  # Canonical URL used for storage


# HTTP timeout for fetching external pages
HTTP_TIMEOUT = 15.0

# User-Agent for fetching pages (browser-like to avoid blocks)
HTTP_USER_AGENT = "Mozilla/5.0 (compatible; 1ClickSEO/1.0)"

# Max HTML size to prevent DoS (2MB)
MAX_HTML_BYTES = 2_000_000
MAX_REDIRECTS = 10


@router.post(
    "/{project_id}/bootstrap",
    response_model=BootstrapResponse,
)
async def bootstrap_project(
    project_id: str,
    current_user: dict = Depends(get_current_user),
):
    """
    Bootstrap a project by fetching its homepage, extracting features,
    running an audit, and creating action proposals.
    
    This is the first step after creating a project - it populates the
    dashboard with initial data.
    
    Rate limited: 10 per hour (free) / 100 per hour (pro).
    
    Returns 403 if user doesn't own the project.
    Returns 404 if project doesn't exist.
    Returns 429 if rate limit exceeded.
    Returns 502 if homepage cannot be fetched.
    """
    # Rate limit check (expensive operation)
    user_plan = current_user.get("plan", "free")
    await rate_limit_bootstrap(current_user["id"], project_id, user_plan)
    
    # 1) Verify access
    project = ensure_user_has_access(current_user["id"], project_id)
    requested_url = project["base_url"]
    
    logger.info(f"Bootstrapping project {project_id} for URL: {requested_url}")
    
    # 2) Fetch homepage HTML with proper headers
    headers = {
        "User-Agent": HTTP_USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.5",
    }
    
    try:
        async with httpx.AsyncClient(timeout=HTTP_TIMEOUT, follow_redirects=False) as client:
            url_to_fetch = requested_url
            response: httpx.Response | None = None

            for _ in range(MAX_REDIRECTS + 1):
                # SSRF defense: validate destination BEFORE each request (strict in production).
                try:
                    assert_safe_public_http_url(url_to_fetch)
                except ValueError as e:
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                        detail=f"Unsafe URL for bootstrap fetch: {e}",
                    )

                response = await client.get(url_to_fetch, headers=headers)

                # Manual redirect handling so we can validate each hop (prevents SSRF via redirects).
                if response.status_code in (301, 302, 303, 307, 308):
                    location = response.headers.get("location")
                    if not location:
                        break
                    url_to_fetch = urljoin(str(response.url), location)
                    continue

                break

            if response is None:
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="Bootstrap fetch failed (no response).",
                )

            if response.status_code in (301, 302, 303, 307, 308):
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail=f"Too many redirects (>{MAX_REDIRECTS}).",
                )

            response.raise_for_status()

            # Anti-DoS: limit HTML size
            if len(response.content) > MAX_HTML_BYTES:
                raise HTTPException(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    detail=f"Page too large (>{MAX_HTML_BYTES // 1_000_000}MB). Cannot process.",
                )

            html = response.text
            fetched_url = str(response.url)  # Final URL after redirects
            status_code = response.status_code
            content_type = response.headers.get("content-type", "")
            content_length = len(html)
    except httpx.TimeoutException:
        logger.warning(f"Timeout fetching {requested_url} (timeout={HTTP_TIMEOUT}s)")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Timeout fetching homepage after {HTTP_TIMEOUT}s: {requested_url}",
        )
    except httpx.HTTPStatusError as e:
        logger.warning(f"HTTP error fetching {requested_url}: {e.response.status_code}")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Failed to fetch homepage: HTTP {e.response.status_code}",
        )
    except httpx.ConnectError as e:
        logger.warning(f"Connection error fetching {requested_url}: {e}")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Connection failed (DNS/network error): {requested_url}",
        )
    except httpx.RequestError as e:
        logger.warning(f"Request error fetching {requested_url}: {type(e).__name__} - {e}")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Failed to fetch homepage: {type(e).__name__}",
        )
    
    # 3) Normalize URL for consistent storage and lookup
    normalized_url = normalize_url(fetched_url)
    
    logger.info(
        f"Fetch successful: requested={requested_url}, "
        f"fetched={fetched_url}, normalized={normalized_url}, "
        f"status={status_code}, size={content_length}"
    )
    
    # 4) Create page document with normalized URL + raw debug fields
    page = Page(
        url=normalized_url,  # NORMALIZED: for index/lookup
        html=html,
        project_id=project_id,
        source="bootstrap",
        status_code=status_code,
        url_requested=requested_url,  # RAW: what user configured
        url_fetched=fetched_url,      # RAW: after redirects
        content_type=content_type,
        content_length=content_length,
    )
    
    is_rebootstrap = False
    try:
        page_id = create_page(page)
        logger.info(f"Created page {page_id} for project {project_id}")
    except DuplicateUrlError as e:
        # Page already exists - use existing_id from error if available (avoids double lookup)
        logger.info(
            f"DuplicateUrlError caught: index={e.index_name}, "
            f"keyValue={e.key_value}, existing_id={e.existing_id}"
        )
        
        if e.existing_id:
            # Fast path: we already know the ID from the error
            page_id = e.existing_id
        else:
            # Fallback: lookup by normalized URL
            existing_page = get_page_by_url(project_id, normalized_url)
            if existing_page is None:
                # This should not happen if normalization is consistent
                logger.error(
                    f"DuplicateUrlError but page not found! "
                    f"project_id={project_id}, normalized_url={normalized_url}, "
                    f"fetched_url={fetched_url}, index={e.index_name}, keyValue={e.key_value}"
                )
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail=f"Page exists but lookup failed. normalized_url={normalized_url}, index={e.index_name}",
                )
            page_id = existing_page["id"]
        
        is_rebootstrap = True
        logger.info(f"Re-bootstrap: reusing existing page {page_id} for project {project_id}")
    
    # 5) Extract features (use normalized URL for consistency)
    extracted = extract_features(html, normalized_url)
    upsert_features(page_id=page_id, url=normalized_url, project_id=project_id, extracted=extracted)
    
    # 6) Run audit (includes scoring + action generation)
    features_for_audit = {
        "page_id": page_id,
        "url": normalized_url,
        **extracted,
    }
    audit = run_audit(features_for_audit, project_config=project.get("recommendation_config"))
    
    
    # 7) Store audit
    history_id = upsert_audit(audit=audit, project_id=project_id)
    
    # 8) Create action proposals
    action_ids = upsert_action_proposals(
        page_id=page_id,
        url=normalized_url,
        actions=audit.get("actions", []),
        source_audit_history_id=history_id,
        project_id=project_id,
    )
    
    logger.info(
        f"Bootstrap complete for project {project_id}: "
        f"score={audit.get('score')}, issues={len(audit.get('issues', []))}, "
        f"actions={len(action_ids)}, rebootstrap={is_rebootstrap}"
    )
    
    return BootstrapResponse(
        page_id=page_id,
        url=normalized_url,
        score=audit.get("score", 0),
        issues_count=len(audit.get("issues", [])),
        actions_count=len(action_ids),
        is_rebootstrap=is_rebootstrap,
        requested_url=requested_url,
        fetched_url=fetched_url,
        normalized_url=normalized_url,
    )
