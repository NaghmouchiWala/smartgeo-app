from __future__ import annotations

import os
import threading
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlencode
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import RedirectResponse
import jwt
from jwt import InvalidTokenError as JWTError

from app.api.deps import rate_limit_current_user, rate_limit_oauth_callback
from app.models.connections import (
    GoogleAuthorizeResponse,
    GoogleConnectRequest,
    GoogleStatusResponse,
    GoogleSyncResponse,
)
from app.services.auth import ALGORITHM, SECRET_KEY, get_current_user
from app.services.google_connections import (
    get_google_connection,
    get_google_credentials,
    get_google_status,
    revoke_google_connection,
    set_google_property,
    set_google_sync_started,
    set_google_sync_result,
    upsert_google_tokens,
)
from app.services.google_oauth import (
    build_authorization_url,
    exchange_code_for_tokens,
    list_gsc_properties,
)
from app.services.gsc_sync import GSC_SYNC_DEFAULT_DAYS, sync_gsc_metrics_for_project
from app.services.projects import ensure_user_has_access
from app.services.utils import get_logger


router = APIRouter(tags=["google_oauth"])
logger = get_logger(__name__)

_STATE_PURPOSE = "gsc_oauth"
_STATE_EXPIRE_MINUTES = 10
_gsc_sync_threads: dict[str, threading.Thread] = {}


def _demo_gsc_properties() -> list[dict[str, str]]:
    return [
        {"site_url": "sc-domain:novahome-living.com", "permission_level": "siteOwner"},
        {"site_url": "https://www.novahome-living.com/", "permission_level": "siteOwner"},
    ]


def _is_demo_google_connection(project_id: str) -> bool:
    connection = get_google_connection(project_id)
    return bool((connection or {}).get("demo_mode"))


def _frontend_base_url() -> str:
    value = (os.getenv("FRONTEND_BASE_URL", "http://localhost:3000") or "").strip().rstrip("/")
    return value or "http://localhost:3000"


def _build_state_token(*, user_id: str, project_id: str) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "purpose": _STATE_PURPOSE,
        "user_id": user_id,
        "project_id": project_id,
        "nonce": uuid4().hex,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=_STATE_EXPIRE_MINUTES)).timestamp()),
    }
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


def _decode_state_token(state_token: str) -> dict:
    payload = jwt.decode(state_token, SECRET_KEY, algorithms=[ALGORITHM])
    if payload.get("purpose") != _STATE_PURPOSE:
        raise JWTError("Invalid OAuth state purpose")
    if not payload.get("user_id") or not payload.get("project_id"):
        raise JWTError("Invalid OAuth state payload")
    return payload


def _redirect_to_dashboard(*, project_id: str, oauth: str, reason: str | None = None) -> RedirectResponse:
    params = {
        "tab": "settings",
        "section": "connections",
        "provider": "google",
        "project_id": project_id,
        "oauth": oauth,
    }
    if reason:
        params["reason"] = reason
    return RedirectResponse(url=f"{_frontend_base_url()}/dashboard?{urlencode(params)}", status_code=status.HTTP_302_FOUND)


def _run_gsc_sync_worker(
    *,
    project_id: str,
    start_date: date | None,
    end_date: date | None,
    row_limit: int,
) -> None:
    try:
        credentials = get_google_credentials(project_id)
        if credentials is None:
            set_google_sync_result(project_id=project_id, success=False, error_message="Google connection not found")
            return
        property_url = credentials.get("gsc_property_url")
        if not property_url:
            set_google_sync_result(project_id=project_id, success=False, error_message="GSC property is not connected yet")
            return

        result = sync_gsc_metrics_for_project(
            project_id=project_id,
            access_token=credentials["access_token"],
            refresh_token=credentials.get("refresh_token"),
            token_expiry=credentials.get("token_expiry"),
            scopes=credentials.get("scopes"),
            property_url=property_url,
            start_date=start_date,
            end_date=end_date,
            row_limit=row_limit,
        )
        set_google_sync_result(project_id=project_id, success=True, sync_summary=result)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Background GSC sync failed for project %s: %r", project_id, exc)
        set_google_sync_result(project_id=project_id, success=False, error_message=str(exc))
    finally:
        _gsc_sync_threads.pop(project_id, None)


@router.get("/auth/google/authorize", response_model=GoogleAuthorizeResponse)
def google_authorize(
    project_id: str = Query(..., min_length=1),
    current_user: dict = Depends(get_current_user),
):
    ensure_user_has_access(current_user["id"], project_id)
    state = _build_state_token(user_id=current_user["id"], project_id=project_id)
    authorization_url = build_authorization_url(state)
    return GoogleAuthorizeResponse(authorization_url=authorization_url)


@router.get("/auth/google/callback")
def google_callback(
    request: Request,
    code: str = Query(..., min_length=1),
    state: str = Query(..., min_length=1),
    _: int = Depends(rate_limit_oauth_callback),
):
    try:
        payload = _decode_state_token(state)
        user_id = str(payload["user_id"])
        project_id = str(payload["project_id"])
        ensure_user_has_access(user_id, project_id)

        tokens = exchange_code_for_tokens(code)
        upsert_google_tokens(
            project_id=project_id,
            user_id=user_id,
            access_token=str(tokens.get("access_token") or ""),
            refresh_token=tokens.get("refresh_token"),
            token_expiry=tokens.get("token_expiry"),
            scopes=tokens.get("scopes") or [],
        )
        return _redirect_to_dashboard(project_id=project_id, oauth="success")
    except JWTError:
        login_url = f"{_frontend_base_url()}/login?{urlencode({'oauth': 'invalid_state'})}"
        return RedirectResponse(url=login_url, status_code=status.HTTP_302_FOUND)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Google OAuth callback failed: %r", exc)
        project_id = request.query_params.get("project_id") or ""
        if project_id:
            return _redirect_to_dashboard(project_id=project_id, oauth="error", reason="oauth_exchange_failed")
        return RedirectResponse(
            url=f"{_frontend_base_url()}/login?{urlencode({'oauth': 'error'})}",
            status_code=status.HTTP_302_FOUND,
        )


@router.get("/projects/{project_id}/gsc/properties")
def gsc_properties(
    project_id: str,
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    ensure_user_has_access(current_user["id"], project_id)
    if _is_demo_google_connection(project_id):
        return {"items": _demo_gsc_properties()}
    credentials = get_google_credentials(project_id)
    if credentials is None:
        raise HTTPException(status_code=404, detail="Google connection not found")
    rows = list_gsc_properties(
        access_token=credentials["access_token"],
        refresh_token=credentials.get("refresh_token"),
        token_expiry=credentials.get("token_expiry"),
        scopes=credentials.get("scopes"),
    )
    return {"items": rows}


@router.post("/projects/{project_id}/gsc/connect")
def gsc_connect_property(
    project_id: str,
    body: GoogleConnectRequest,
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    ensure_user_has_access(current_user["id"], project_id)
    if _is_demo_google_connection(project_id):
        allowed = {row["site_url"] for row in _demo_gsc_properties()}
        if body.gsc_property_url not in allowed:
            raise HTTPException(status_code=422, detail="Selected GSC property is not accessible for this connection")
        doc = set_google_property(project_id=project_id, gsc_property_url=body.gsc_property_url)
        if doc is None:
            raise HTTPException(status_code=404, detail="Google connection not found")
        return {"status": doc.get("status"), "gsc_property_url": doc.get("gsc_property_url")}
    credentials = get_google_credentials(project_id)
    if credentials is None:
        raise HTTPException(status_code=404, detail="Google connection not found")
    properties = list_gsc_properties(
        access_token=credentials["access_token"],
        refresh_token=credentials.get("refresh_token"),
        token_expiry=credentials.get("token_expiry"),
        scopes=credentials.get("scopes"),
    )
    allowed = {row["site_url"] for row in properties}
    if body.gsc_property_url not in allowed:
        raise HTTPException(status_code=422, detail="Selected GSC property is not accessible for this connection")
    doc = set_google_property(project_id=project_id, gsc_property_url=body.gsc_property_url)
    if doc is None:
        raise HTTPException(status_code=404, detail="Google connection not found")
    return {"status": doc.get("status"), "gsc_property_url": doc.get("gsc_property_url")}


@router.post("/projects/{project_id}/gsc/sync", response_model=GoogleSyncResponse)
def gsc_sync(
    project_id: str,
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    row_limit: int = Query(default=1000, ge=1, le=5000),
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    ensure_user_has_access(current_user["id"], project_id)
    if _is_demo_google_connection(project_id):
        end = end_date or date.today()
        start = start_date or (end - timedelta(days=GSC_SYNC_DEFAULT_DAYS - 1))
        result = {
            "rows_fetched": 1284,
            "pages_matched": 10,
            "pages_updated": 10,
            "history_points_written": 240,
            "chunks_processed": 13,
            "unmatched_urls": [
                "https://www.novahome-living.com/collections/outdoor-clearance",
                "https://www.novahome-living.com/blog/how-to-store-wool-rugs",
            ],
            "start_date": start,
            "end_date": end,
        }
        set_google_sync_result(project_id=project_id, success=True, sync_summary=result)
        return GoogleSyncResponse(**result)
    credentials = get_google_credentials(project_id)
    if credentials is None:
        raise HTTPException(status_code=404, detail="Google connection not found")
    property_url = credentials.get("gsc_property_url")
    if not property_url:
        raise HTTPException(status_code=422, detail="GSC property is not connected yet")
    current_status = get_google_status(project_id)
    if current_status.get("syncing"):
        return GoogleSyncResponse(
            accepted=True,
            in_progress=True,
            message="A Google Search Console sync is already running.",
            start_date=start_date or (date.today() - timedelta(days=GSC_SYNC_DEFAULT_DAYS - 1)),
            end_date=end_date or date.today(),
        )

    started_doc = set_google_sync_started(project_id=project_id)
    if started_doc is None:
        raise HTTPException(status_code=404, detail="Google connection not found")

    worker = threading.Thread(
        target=_run_gsc_sync_worker,
        kwargs={
            "project_id": project_id,
            "start_date": start_date,
            "end_date": end_date,
            "row_limit": row_limit,
        },
        daemon=True,
        name=f"gsc-sync-{project_id[:8]}",
    )
    _gsc_sync_threads[project_id] = worker
    worker.start()
    return GoogleSyncResponse(
        accepted=True,
        in_progress=True,
        message="Google Search Console sync started.",
        start_date=start_date or (date.today() - timedelta(days=GSC_SYNC_DEFAULT_DAYS - 1)),
        end_date=end_date or date.today(),
    )


@router.delete("/projects/{project_id}/gsc/disconnect")
def gsc_disconnect(
    project_id: str,
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    ensure_user_has_access(current_user["id"], project_id)
    doc = revoke_google_connection(project_id)
    if doc is None:
        return {"status": "NOT_CONNECTED"}
    return {"status": doc.get("status", "REVOKED")}


@router.get("/projects/{project_id}/gsc/status", response_model=GoogleStatusResponse)
def gsc_status(
    project_id: str,
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    ensure_user_has_access(current_user["id"], project_id)
    payload = get_google_status(project_id)
    return GoogleStatusResponse(**payload)

