from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.deps import rate_limit_current_user
from app.models.crawl_job import (
    CancelJobResponse,
    CreateCrawlJobRequest,
    CrawlJobResponse,
)
from app.services.auth import get_current_user
from app.services.crawl_jobs import (
    create_crawl_job,
    get_crawl_job,
    list_crawl_jobs,
    request_cancel_crawl_job,
)
from app.services.crawl_queue import list_job_errors, list_job_urls
from app.services.projects import ensure_user_has_access


router = APIRouter(prefix="/projects/{project_id}/crawl-jobs", tags=["crawl-jobs"])


@router.post("", response_model=CrawlJobResponse, status_code=status.HTTP_201_CREATED)
def create_job(
    project_id: str,
    payload: CreateCrawlJobRequest,
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    project = ensure_user_has_access(current_user["id"], project_id)
    try:
        job = create_crawl_job(
            project_id=project_id,
            created_by_user_id=current_user["id"],
            plan=current_user.get("plan", "free"),
            base_url=project["base_url"],
            payload=payload.model_dump(),
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    return CrawlJobResponse(
        id=job["id"],
        project_id=job["project_id"],
        status=job["status"],
        strategy=job["strategy"],
        config=job["config"],
        stats=job["stats"],
        created_at=job["created_at"],
        updated_at=job["updated_at"],
        started_at=job.get("started_at"),
        finished_at=job.get("finished_at"),
        not_before_at=job.get("not_before_at"),
        cancel_requested_at=job.get("cancel_requested_at"),
        failure_reason=job.get("failure_reason"),
    )


@router.get("", response_model=list[CrawlJobResponse])
def list_jobs(
    project_id: str,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    ensure_user_has_access(current_user["id"], project_id)
    jobs = list_crawl_jobs(project_id=project_id, limit=limit, offset=offset)
    return [
        CrawlJobResponse(
            id=job["id"],
            project_id=job["project_id"],
            status=job["status"],
            strategy=job["strategy"],
            config=job["config"],
            stats=job["stats"],
            created_at=job["created_at"],
            updated_at=job["updated_at"],
            started_at=job.get("started_at"),
            finished_at=job.get("finished_at"),
            not_before_at=job.get("not_before_at"),
            cancel_requested_at=job.get("cancel_requested_at"),
            failure_reason=job.get("failure_reason"),
        )
        for job in jobs
    ]


@router.get("/{job_id}", response_model=CrawlJobResponse)
def get_job(
    project_id: str,
    job_id: str,
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    ensure_user_has_access(current_user["id"], project_id)
    job = get_crawl_job(project_id=project_id, job_id=job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Crawl job not found")
    return CrawlJobResponse(
        id=job["id"],
        project_id=job["project_id"],
        status=job["status"],
        strategy=job["strategy"],
        config=job["config"],
        stats=job["stats"],
        created_at=job["created_at"],
        updated_at=job["updated_at"],
        started_at=job.get("started_at"),
        finished_at=job.get("finished_at"),
        not_before_at=job.get("not_before_at"),
        cancel_requested_at=job.get("cancel_requested_at"),
        failure_reason=job.get("failure_reason"),
    )


@router.post("/{job_id}/cancel", response_model=CancelJobResponse)
def cancel_job(
    project_id: str,
    job_id: str,
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    ensure_user_has_access(current_user["id"], project_id)
    job = request_cancel_crawl_job(project_id=project_id, job_id=job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Crawl job not found or already terminal")
    return CancelJobResponse(
        job_id=job["id"],
        status=job["status"],
        cancel_requested_at=job["cancel_requested_at"],
    )


@router.get("/{job_id}/errors")
def get_job_errors(
    project_id: str,
    job_id: str,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    ensure_user_has_access(current_user["id"], project_id)
    job = get_crawl_job(project_id=project_id, job_id=job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Crawl job not found")
    return {
        "items": list_job_errors(job_id=job_id, limit=limit, offset=offset),
        "limit": limit,
        "offset": offset,
    }


@router.get("/{job_id}/urls")
def get_job_urls(
    project_id: str,
    job_id: str,
    state: str | None = Query(default=None),
    source: str | None = Query(default=None, description="SITEMAP, CRAWL, SITEMAP_ONLY, CRAWL_ONLY, or BOTH"),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    ensure_user_has_access(current_user["id"], project_id)
    job = get_crawl_job(project_id=project_id, job_id=job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Crawl job not found")
    return {
        "items": list_job_urls(job_id=job_id, state=state, source=source, limit=limit, offset=offset),
        "limit": limit,
        "offset": offset,
    }
