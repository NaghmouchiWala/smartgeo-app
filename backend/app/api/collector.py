"""
Collector API — endpoints for external collectors (Chrome Extension / Docker / CLI).

Authentication: Collector-scoped JWT tokens issued via /collector/token.
The token grants limited access: pull tasks + push HTML.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Header, HTTPException, status

from app.api.deps import rate_limit_current_user
from app.models.collector import (
    CollectorStatusResponse,
    CollectorTaskItem,
    CollectorTasksResponse,
    GenerateTokenRequest,
    GenerateTokenResponse,
    HeartbeatRequest,
    HeartbeatResponse,
    IngestRequest,
    IngestResponse,
)
from app.services.auth import get_current_user
from app.services.collector_service import (
    claim_collector_task,
    collector_heartbeat,
    create_collector_token,
    get_collector_status,
    get_pending_tasks,
    ingest_html,
    verify_collector_token,
)
from app.services.projects import ensure_user_has_access


router = APIRouter(prefix="/collector", tags=["collector"])


# ---------------------------------------------------------------------------
# Auth dependency for collector-scoped tokens
# ---------------------------------------------------------------------------

def _get_collector_identity(
    x_collector_key: str | None = Header(None),
) -> dict:
    """
    FastAPI dependency: validate collector token from X-Collector-Key header.
    Returns the decoded payload with project_id and user_id (sub).
    """
    if not x_collector_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing X-Collector-Key header",
        )

    payload = verify_collector_token(x_collector_key)
    if not payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired collector token",
        )

    return payload


# ---------------------------------------------------------------------------
# Token generation (requires normal user auth)
# ---------------------------------------------------------------------------

@router.post("/token", response_model=GenerateTokenResponse)
def generate_token(
    body: GenerateTokenRequest,
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    """Generate a collector token for a project. Requires user authentication."""
    ensure_user_has_access(current_user["id"], body.project_id)

    result = create_collector_token(
        project_id=body.project_id,
        user_id=current_user["id"],
    )
    return GenerateTokenResponse(**result)


# ---------------------------------------------------------------------------
# Collector-facing endpoints (authenticated with collector token)
# ---------------------------------------------------------------------------

@router.get("/tasks/{project_id}", response_model=CollectorTasksResponse)
def list_tasks(
    project_id: str,
    identity: dict = Depends(_get_collector_identity),
):
    """Pull pending URLs that need client-side fetching."""
    if identity.get("project_id") != project_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Token not scoped for this project",
        )

    tasks = get_pending_tasks(project_id=project_id)
    return CollectorTasksResponse(
        tasks=[CollectorTaskItem(**t) for t in tasks],
        total=len(tasks),
    )


@router.post("/ingest", response_model=IngestResponse)
def submit_html(
    body: IngestRequest,
    identity: dict = Depends(_get_collector_identity),
):
    """
    Receive fetched HTML from a collector and run the full pipeline.
    The collector fetches the HTML client-side (residential IP) and sends it here.
    """
    project_id = identity["project_id"]

    # If linked to a crawl job URL, claim it first
    if body.job_id and body.url_key:
        # Claiming is best-effort — the URL might have been processed already
        pass

    try:
        result = ingest_html(
            project_id=project_id,
            user_id=identity["sub"],
            url=body.url,
            html=body.html,
            job_id=body.job_id,
            url_key=body.url_key,
            status_code=body.status_code,
            content_type=body.content_type,
            collector_id=body.collector_id,
        )
    except ValueError as exc:
        detail = str(exc)
        # Return appropriate HTTP status based on error type
        if "Rate limit" in detail:
            raise HTTPException(status_code=429, detail=detail) from exc
        if "not in scope" in detail or "locked by another" in detail or "expected FETCHING_COLLECTOR" in detail:
            raise HTTPException(status_code=403, detail=detail) from exc
        raise HTTPException(status_code=400, detail=detail) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Pipeline error: {str(exc)[:200]}") from exc

    return IngestResponse(**result)


@router.post("/heartbeat", response_model=HeartbeatResponse)
def heartbeat(
    body: HeartbeatRequest,
    identity: dict = Depends(_get_collector_identity),
):
    """Record collector heartbeat for health monitoring."""
    result = collector_heartbeat(
        project_id=identity["project_id"],
        collector_id=body.collector_id,
        pages_count=body.pages_count,
    )
    return HeartbeatResponse(**result)


# ---------------------------------------------------------------------------
# Status endpoint (normal user auth)
# ---------------------------------------------------------------------------

@router.get("/status/{project_id}", response_model=CollectorStatusResponse)
def status_check(
    project_id: str,
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    """Get collector status for a project (needs collector? active? progress?)."""
    ensure_user_has_access(current_user["id"], project_id)
    result = get_collector_status(project_id=project_id)
    return CollectorStatusResponse(**result)
