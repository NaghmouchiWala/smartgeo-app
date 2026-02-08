from __future__ import annotations

from fastapi import APIRouter, Depends, status

from app.api.deps import rate_limit_current_user
from app.models.onboarding import OnboardingStatusResponse, QuickScanResponse
from app.services.auth import get_current_user
from app.services.onboarding import QUICK_SCAN_MAX_URLS, get_onboarding_status, launch_quick_scan
from app.services.projects import ensure_user_has_access


router = APIRouter(prefix="/projects", tags=["onboarding"])


@router.post("/{project_id}/quick-scan", response_model=QuickScanResponse, status_code=status.HTTP_202_ACCEPTED)
def start_quick_scan(
    project_id: str,
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    project = ensure_user_has_access(current_user["id"], project_id)
    job, created = launch_quick_scan(
        project_id=project_id,
        user_id=current_user["id"],
        plan=current_user.get("plan", "free"),
        base_url=project["base_url"],
    )
    return QuickScanResponse(
        job_id=job["id"],
        status=job["status"],
        max_urls=min(QUICK_SCAN_MAX_URLS, int(job.get("config", {}).get("max_urls_total", QUICK_SCAN_MAX_URLS))),
        message="Quick scan started." if created else "Quick scan already running.",
    )


@router.get("/{project_id}/onboarding-status", response_model=OnboardingStatusResponse)
def onboarding_status(
    project_id: str,
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    ensure_user_has_access(current_user["id"], project_id)
    status_payload = get_onboarding_status(project_id=project_id)
    return OnboardingStatusResponse(**status_payload)
