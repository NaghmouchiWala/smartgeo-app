from __future__ import annotations

import os
from datetime import date, datetime, timezone
from typing import Any

from app.services.utils import get_logger


logger = get_logger(__name__)

SCOPES = ["https://www.googleapis.com/auth/webmasters.readonly"]


def _oauth_client_config() -> dict[str, Any]:
    client_id = (os.getenv("GOOGLE_CLIENT_ID", "") or os.getenv("GOOGLE_OAUTH_CLIENT_ID", "") or "").strip()
    client_secret = (os.getenv("GOOGLE_CLIENT_SECRET", "") or "").strip()
    redirect_uri = (os.getenv("GOOGLE_REDIRECT_URI", "") or "").strip()
    if not client_id or not client_secret or not redirect_uri:
        raise RuntimeError("Google OAuth env vars are missing: GOOGLE_CLIENT_ID or GOOGLE_OAUTH_CLIENT_ID, GOOGLE_CLIENT_SECRET, GOOGLE_REDIRECT_URI")
    return {
        "web": {
            "client_id": client_id,
            "client_secret": client_secret,
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
            "redirect_uris": [redirect_uri],
        }
    }


def _require_google_libs():
    try:
        from google_auth_oauthlib.flow import Flow
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(
            "Google OAuth dependencies are unavailable. Install google-auth, google-auth-oauthlib and google-api-python-client."
        ) from exc
    return Flow, Credentials, build


def build_authorization_url(state: str) -> str:
    Flow, _, _ = _require_google_libs()
    config = _oauth_client_config()
    redirect_uri = config["web"]["redirect_uris"][0]

    flow = Flow.from_client_config(config, scopes=SCOPES, state=state)
    flow.redirect_uri = redirect_uri
    url, _ = flow.authorization_url(
        access_type="offline",
        include_granted_scopes="true",
        prompt="consent",
    )
    return url


def exchange_code_for_tokens(code: str) -> dict[str, Any]:
    Flow, _, _ = _require_google_libs()
    config = _oauth_client_config()
    redirect_uri = config["web"]["redirect_uris"][0]

    flow = Flow.from_client_config(config, scopes=SCOPES)
    flow.redirect_uri = redirect_uri
    flow.fetch_token(code=code)
    credentials = flow.credentials
    return {
        "access_token": credentials.token,
        "refresh_token": credentials.refresh_token,
        "token_expiry": credentials.expiry,
        "scopes": list(credentials.scopes or []),
    }


def _build_credentials(
    *,
    access_token: str,
    refresh_token: str | None,
    token_expiry: datetime | None,
    scopes: list[str] | None,
):
    _, Credentials, _ = _require_google_libs()
    config = _oauth_client_config()
    expiry = _google_credentials_expiry(token_expiry)
    return Credentials(
        token=access_token,
        refresh_token=refresh_token,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=config["web"]["client_id"],
        client_secret=config["web"]["client_secret"],
        scopes=scopes or SCOPES,
        expiry=expiry,
    )


def _google_credentials_expiry(token_expiry: datetime | None) -> datetime | None:
    if token_expiry is None:
        return None
    if token_expiry.tzinfo is None:
        return token_expiry
    return token_expiry.astimezone(timezone.utc).replace(tzinfo=None)


def list_gsc_properties(
    *,
    access_token: str,
    refresh_token: str | None,
    token_expiry: datetime | None,
    scopes: list[str] | None,
) -> list[dict[str, str]]:
    credentials = _build_credentials(
        access_token=access_token,
        refresh_token=refresh_token,
        token_expiry=token_expiry,
        scopes=scopes,
    )
    _, _, build = _require_google_libs()
    service = build("searchconsole", "v1", credentials=credentials)
    response = service.sites().list().execute() or {}
    rows = response.get("siteEntry") or []
    return [
        {
            "site_url": str(row.get("siteUrl") or ""),
            "permission_level": str(row.get("permissionLevel") or ""),
        }
        for row in rows
        if row.get("siteUrl")
    ]


def query_gsc_rows(
    *,
    access_token: str,
    refresh_token: str | None,
    token_expiry: datetime | None,
    scopes: list[str] | None,
    property_url: str,
    start_date: date,
    end_date: date,
    dimensions: list[str] | None = None,
    row_limit: int = 1000,
    start_row: int = 0,
) -> list[dict[str, Any]]:
    credentials = _build_credentials(
        access_token=access_token,
        refresh_token=refresh_token,
        token_expiry=token_expiry,
        scopes=scopes,
    )
    _, _, build = _require_google_libs()
    service = build("searchconsole", "v1", credentials=credentials)
    body = {
        "startDate": start_date.isoformat(),
        "endDate": end_date.isoformat(),
        "dimensions": list(dimensions or ["page"]),
        "rowLimit": row_limit,
        "startRow": max(0, int(start_row)),
    }
    response = service.searchanalytics().query(siteUrl=property_url, body=body).execute() or {}
    rows = response.get("rows") or []
    return [row for row in rows if isinstance(row, dict)]

