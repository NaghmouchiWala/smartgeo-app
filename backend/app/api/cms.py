from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse
import zipfile

from fastapi import APIRouter, Depends, HTTPException, Query
import httpx
from fastapi.responses import StreamingResponse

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
    set_cms_companion_status,
    set_cms_sync_result,
    upsert_cms_connection,
    upsert_cms_mapping,
)
from app.services.cms_factory import build_cms_client, build_cms_client_from_credentials
from app.services.cms_preview import generate_preview
from app.services.cms_visible_descriptions import clean_cms_visible_description
from app.services.cms_write_policy import resolve_action_write_policy
from app.services.cms_wordpress import WordPressClient, WordPressComClient, is_wordpress_com_host
from app.services.fact_bank import build_fact_bank
from app.services.mongo import get_db
from app.services.projects import ensure_user_has_access, normalize_base_url
from app.services.ssrf import assert_safe_public_http_url
from app.services.utils import normalize_url, parse_datetime_optional, validate_object_id


router = APIRouter(prefix="/projects/{project_id}/cms", tags=["cms"])
WORDPRESS_COMPANION_DIR = Path(__file__).resolve().parents[3] / "wordpress-companion"
TRACKING_QUERY_KEYS = {"fbclid", "gclid", "mc_cid", "mc_eid", "msclkid"}


async def _close_cms_client(client: Any) -> None:
    close = getattr(client, "aclose", None)
    if callable(close):
        await close()


def _sanitize_cms_base_url(url: str) -> str:
    normalized = normalize_base_url(url)
    parsed = urlparse(normalized)
    cleaned_path = (parsed.path or "").rstrip("/")
    return urlunparse((parsed.scheme, parsed.netloc, cleaned_path, "", "", ""))


def _www_variant(host: str) -> str | None:
    if not host:
        return None
    if host.startswith("www."):
        return host[4:] or None
    return f"www.{host}"


def _canonical_mapping_site(project_base_url: str, cms_base_url: str) -> tuple[str | None, str | None]:
    project = urlparse(normalize_url(project_base_url))
    cms = urlparse(normalize_url(cms_base_url))
    project_host = (project.hostname or "").lower()
    cms_host = (cms.hostname or "").lower()
    project_scheme = (project.scheme or "").lower()
    cms_scheme = (cms.scheme or "").lower()

    canonical_host: str | None = None
    canonical_scheme: str | None = None

    if project_host and cms_host:
        if project_host == cms_host:
            canonical_host = project_host
        else:
            project_www = _www_variant(project_host)
            cms_www = _www_variant(cms_host)
            if project_www and cms_host == project_www:
                canonical_host = project_host
            elif cms_www and project_host == cms_www:
                canonical_host = project_host

    if canonical_host and project_scheme in {"http", "https"} and cms_scheme in {"http", "https"}:
        canonical_scheme = project_scheme

    return canonical_scheme, canonical_host


def _hosts_match_with_www_alias(project_base_url: str, cms_base_url: str) -> tuple[bool, str, str]:
    project = urlparse(normalize_url(project_base_url))
    cms = urlparse(normalize_url(cms_base_url))
    project_host = (project.hostname or "").lower()
    cms_host = (cms.hostname or "").lower()
    if not project_host or not cms_host:
        return True, project_host, cms_host
    if project_host == cms_host:
        return True, project_host, cms_host
    project_www = _www_variant(project_host)
    cms_www = _www_variant(cms_host)
    return bool((project_www and cms_host == project_www) or (cms_www and project_host == cms_www)), project_host, cms_host


def _strip_tracking_query(query: str) -> str:
    if not query:
        return ""
    filtered = [
        (key, value)
        for key, value in parse_qsl(query, keep_blank_values=True)
        if key.lower() not in TRACKING_QUERY_KEYS and not key.lower().startswith("utm_")
    ]
    return urlencode(filtered, doseq=True)


def _mapping_lookup_url(
    url: str,
    *,
    canonical_scheme: str | None = None,
    canonical_host: str | None = None,
) -> str:
    normalized = normalize_url(url)
    if not normalized:
        return normalized
    parsed = urlparse(normalized)

    scheme = parsed.scheme
    host = (parsed.hostname or "").lower()
    port = parsed.port
    path = parsed.path or ""
    query = _strip_tracking_query(parsed.query)

    if canonical_host:
        host_alias = _www_variant(canonical_host)
        if host == canonical_host or (host_alias and host == host_alias):
            host = canonical_host
            if canonical_scheme:
                scheme = canonical_scheme

    if path and path != "/":
        path = path.rstrip("/")

    netloc = host
    if port is not None:
        if not ((scheme == "https" and port == 443) or (scheme == "http" and port == 80)):
            netloc = f"{host}:{port}"

    return urlunparse((scheme, netloc, path, parsed.params, query, ""))


def _project_pages_map(
    project_id: str,
    *,
    canonical_scheme: str | None = None,
    canonical_host: str | None = None,
) -> dict[str, str]:
    validate_object_id(project_id, "project_id")
    db = get_db()
    out: dict[str, str] = {}
    for row in db["pages"].find({"project_id": project_id}, {"_id": 1, "url": 1}):
        normalized = _mapping_lookup_url(
            str(row.get("url") or ""),
            canonical_scheme=canonical_scheme,
            canonical_host=canonical_host,
        )
        if normalized:
            out[normalized] = str(row["_id"])
    return out


def _extract_mapping_fields(
    resource: dict[str, Any],
    resource_type: str,
    *,
    cms_type: str,
    base_url: str,
    client: Any | None = None,
) -> dict[str, Any]:
    if cms_type in {"shopify", "prestashop"}:
        if client is None:
            raise ValueError(f"{cms_type.title()} mapping extraction requires a client instance")
        return client.extract_mapping_fields(resource, resource_type)
    if is_wordpress_com_host(base_url):
        return WordPressComClient.extract_mapping_fields(resource, resource_type)
    return WordPressClient.extract_mapping_fields(resource, resource_type)


def _attach_store_currency(resource: dict[str, Any], currency: str | None) -> dict[str, Any]:
    if not currency or resource.get("currency") or resource.get("price_currency"):
        return resource
    enriched = dict(resource)
    enriched["currency"] = currency
    return enriched


def _clean_cms_excerpt(value: Any) -> str:
    return clean_cms_visible_description(value)


def _cms_mapping_feature_updates(mapping_fields: dict[str, Any]) -> dict[str, Any]:
    offer = mapping_fields.get("cms_offer") if isinstance(mapping_fields.get("cms_offer"), dict) else {}
    updates: dict[str, Any] = {}
    if offer:
        price = str(offer.get("price") or "").strip()
        currency = str(offer.get("currency") or "").strip().upper()
        availability = str(offer.get("availability") or "").strip()
        if price:
            updates["price_value"] = price
            updates["price"] = price
        if currency:
            updates["price_currency"] = currency
            updates["currency"] = currency
        if availability:
            updates["availability"] = availability
        updates["cms_offer"] = offer
    excerpt = _clean_cms_excerpt(mapping_fields.get("cms_excerpt"))
    if excerpt:
        updates["cms_visible_description"] = excerpt
    return updates


def _update_page_features_with_cms_data(*, project_id: str, page_id: str, mapping_fields: dict[str, Any]) -> None:
    updates = _cms_mapping_feature_updates(mapping_fields)
    if not updates:
        return
    db = get_db()
    current = db["page_features"].find_one({"project_id": project_id, "page_id": page_id}) or {}
    merged = dict(current)
    merged.update(updates)
    updates["fact_bank"] = build_fact_bank(merged)
    updates["cms_data_updated_at"] = datetime.now(timezone.utc)
    updates["project_id"] = project_id
    updates["page_id"] = page_id
    db["page_features"].update_one(
        {"project_id": project_id, "page_id": page_id},
        {"$set": updates, "$setOnInsert": {"created_at": datetime.now(timezone.utc)}},
        upsert=True,
    )


async def _sync_resources(
    client: Any,
    *,
    cms_type: str,
    connection_capabilities: list[str] | None = None,
) -> tuple[list[tuple[str, dict[str, Any]]], list[str]]:
    warnings: list[str] = []
    if cms_type == "shopify":
        resources: list[tuple[str, dict[str, Any]]] = []

        next_page: str | None = None
        while True:
            products, next_page = await client.list_products(page_info=next_page)
            resources.extend(("product", row) for row in products)
            if not next_page:
                break

        next_page = None
        while True:
            pages, next_page = await client.list_pages(page_info=next_page)
            resources.extend(("page", row) for row in pages)
            if not next_page:
                break

        return resources, warnings

    if cms_type == "prestashop":
        resources: list[tuple[str, dict[str, Any]]] = []
        page = 1
        while True:
            products = await client.list_products(page=page)
            resources.extend(("product", row) for row in products)
            if len(products) < 100:
                break
            page += 1

        page = 1
        while True:
            cms_pages = await client.list_pages(page=page)
            resources.extend(("cms_page", row) for row in cms_pages)
            if len(cms_pages) < 100:
                break
            page += 1

        return resources, warnings

    resources = []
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

    if cms_type == "wordpress" and "products" in (connection_capabilities or []):
        store_currency: str | None = None
        get_store_currency = getattr(client, "get_store_currency", None)
        if callable(get_store_currency):
            try:
                store_currency = await get_store_currency()
            except Exception:
                store_currency = None
        products_page = 1
        total_product_pages = 1
        while True:
            try:
                products, total_pages = await client.list_products(page=products_page)
                total_product_pages = total_pages
            except httpx.HTTPStatusError as exc:
                if products_page == 1:
                    raise
                products, recovery_warnings = await _recover_wordpress_product_page(
                    client,
                    failed_page=products_page,
                )
                warnings.extend(recovery_warnings)
            resources.extend(("product", _attach_store_currency(row, store_currency)) for row in products)
            if products_page >= total_product_pages:
                break
            products_page += 1

    if cms_type == "wordpress" and (
        "product_categories" in (connection_capabilities or [])
        or "companion_taxonomy_sync" in (connection_capabilities or [])
    ):
        categories_page = 1
        while True:
            categories, total_pages = await client.list_product_categories(page=categories_page)
            resources.extend(("product_cat", row) for row in categories)
            if categories_page >= total_pages:
                break
            categories_page += 1

    return resources, warnings


async def _recover_wordpress_product_page(
    client: Any,
    *,
    failed_page: int,
) -> tuple[list[dict[str, Any]], list[str]]:
    small_per_page = 20
    large_per_page = 100
    chunks_per_page = large_per_page // small_per_page
    start_page = ((failed_page - 1) * chunks_per_page) + 1
    end_page = failed_page * chunks_per_page
    recovered: list[dict[str, Any]] = []
    failed_chunks = 0

    for chunk_page in range(start_page, end_page + 1):
        try:
            products, _ = await client.list_products(page=chunk_page, per_page=small_per_page)
        except httpx.HTTPStatusError:
            failed_chunks += 1
            continue
        recovered.extend(products)

    if recovered:
        suffix = "es" if failed_chunks != 1 else ""
        return recovered, [
            "WordPress could not return one large product batch, so SmartGEO retried it in smaller parts. "
            f"{len(recovered)} products were linked from that batch and {failed_chunks} smaller batch{suffix} could not be read."
        ]
    return [], [
        "WordPress could not return one product batch during sync. "
        "The rest of the site was still checked, but that batch will need another sync attempt later."
    ]


def _to_status_response(project_id: str) -> CmsStatusResponse:
    connection = get_cms_connection(project_id)
    if connection is None:
        return CmsStatusResponse(status="NOT_CONNECTED")
    return CmsStatusResponse(
        status=connection.get("status", "NOT_CONNECTED"),
        cms_type=connection.get("cms_type"),
        base_url=connection.get("base_url"),
        updated_at=connection.get("updated_at"),
        last_sync_at=connection.get("last_sync_at"),
        sync_error=connection.get("sync_error"),
        capabilities=connection.get("capabilities") or [],
        seo_provider=connection.get("seo_provider"),
        seo_provider_details=connection.get("seo_provider_details") or {},
        companion_installed=bool(connection.get("companion_installed")),
        companion_compatible=bool(connection.get("companion_compatible")),
        companion_version=connection.get("companion_version"),
        companion_capabilities=connection.get("companion_capabilities") or [],
        companion_error=connection.get("companion_error"),
    )


async def _refresh_wordpress_companion_status(*, project_id: str) -> CmsStatusResponse:
    connection = await asyncio.to_thread(get_cms_connection, project_id)
    credentials = await asyncio.to_thread(get_cms_credentials, project_id)
    if connection is None or credentials is None or connection.get("status") == "DISCONNECTED":
        raise HTTPException(status_code=404, detail="CMS connection not found")
    if str(connection.get("cms_type") or "") != "wordpress":
        raise HTTPException(status_code=409, detail="SmartGEO WordPress Companion is only supported for WordPress connections")

    client = build_cms_client_from_credentials(connection=connection, credentials=credentials)
    try:
        companion_state = {"companion_installed": False, "companion_compatible": False, "companion_capabilities": []}
        get_companion_status = getattr(client, "get_companion_status", None)
        if callable(get_companion_status):
            companion_state = await get_companion_status()
        await asyncio.to_thread(
            set_cms_companion_status,
            project_id=project_id,
            companion_installed=bool(companion_state.get("companion_installed")),
            companion_compatible=bool(companion_state.get("companion_compatible")),
            companion_version=companion_state.get("companion_version"),
            companion_capabilities=companion_state.get("companion_capabilities") or [],
            companion_error=companion_state.get("companion_error"),
            seo_provider=companion_state.get("seo_provider"),
            seo_provider_details=companion_state.get("seo_provider_details") or {},
        )
        return await asyncio.to_thread(_to_status_response, project_id)
    finally:
        await _close_cms_client(client)


def _build_wordpress_companion_zip() -> bytes:
    if not WORDPRESS_COMPANION_DIR.exists():
        raise FileNotFoundError("WordPress companion directory not found")
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in WORDPRESS_COMPANION_DIR.rglob("*"):
            if path.is_dir():
                continue
            archive.write(
                path,
                arcname=str(Path("smartgeo-companion") / path.relative_to(WORDPRESS_COMPANION_DIR)).replace("\\", "/"),
            )
    buffer.seek(0)
    return buffer.getvalue()


@router.post("/connect", response_model=CmsStatusResponse)
async def cms_connect(
    project_id: str,
    body: CmsConnectRequest,
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    project = await asyncio.to_thread(ensure_user_has_access, current_user["id"], project_id)
    if body.cms_type.value == "wordpress":
        if not body.username or not body.app_password:
            raise HTTPException(status_code=422, detail="WordPress requires username and application password")
        auth_method = "wpcom_public_api" if is_wordpress_com_host(body.base_url) else "application_password"
        credentials = {"username": body.username, "app_password": body.app_password}
    elif body.cms_type.value == "shopify":
        if not body.access_token:
            raise HTTPException(status_code=422, detail="Shopify requires an access token")
        auth_method = "admin_api_access_token"
        credentials = {"access_token": body.access_token}
    elif body.cms_type.value == "prestashop":
        if not body.api_key:
            raise HTTPException(status_code=422, detail="PrestaShop requires a webservice API key")
        if not normalize_base_url(body.base_url).startswith("https://"):
            raise HTTPException(status_code=422, detail="PrestaShop requires HTTPS")
        auth_method = "webservice_api_key"
        credentials = {"api_key": body.api_key}
        if body.language_id is not None:
            credentials["language_id"] = str(body.language_id)
        if body.shop_id is not None:
            credentials["shop_id"] = str(body.shop_id)
    else:
        raise HTTPException(status_code=422, detail=f"Unsupported CMS type: {body.cms_type.value}")

    try:
        base_url = _sanitize_cms_base_url(body.base_url)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    try:
        assert_safe_public_http_url(base_url, allow_local_in_dev=False)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    if not is_wordpress_com_host(base_url):
        hosts_match, project_host, cms_host = _hosts_match_with_www_alias(str(project.get("base_url") or ""), base_url)
        if not hosts_match:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"The selected project is {project_host}, but the CMS URL is {cms_host}. "
                    "Select the matching project first, or update the CMS site URL."
                ),
            )

    client = build_cms_client(
        cms_type=body.cms_type.value,
        base_url=base_url,
        username=body.username or "",
        app_password=body.app_password or "",
        access_token=body.access_token or "",
        api_key=body.api_key or "",
        language_id=str(body.language_id or ""),
        shop_id=str(body.shop_id or ""),
    )
    try:
        health = await client.test_connection()
    except httpx.HTTPStatusError as exc:
        status_code = exc.response.status_code
        if body.cms_type.value == "shopify":
            if status_code in (401, 403):
                message = "Shopify auth failed. Verify the Admin API access token."
            elif status_code == 404:
                message = "Shopify API endpoint not found. Verify the store URL."
            else:
                message = f"Shopify returned HTTP {status_code}."
        elif body.cms_type.value == "prestashop":
            if status_code in (401, 403):
                message = "PrestaShop auth failed. Verify the webservice key permissions."
            elif status_code == 404:
                message = "PrestaShop API endpoint not found. Verify the store URL and webservice path."
            else:
                message = f"PrestaShop returned HTTP {status_code}."
        else:
            if status_code in (401, 403):
                message = "WordPress auth failed. Verify username and application password."
            elif status_code == 404:
                message = "WordPress API endpoint not found for this site. Verify the site URL and API availability."
            else:
                message = f"WordPress returned HTTP {status_code}."
        raise HTTPException(status_code=502, detail=message) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"{body.cms_type.value.title()} network error: {type(exc).__name__}",
        ) from exc
    except Exception as exc:  # noqa: BLE001
        detail = str(exc) if body.cms_type.value == "prestashop" else type(exc).__name__
        raise HTTPException(
            status_code=502,
            detail=f"{body.cms_type.value.title()} connection failed: {detail}",
        ) from exc
    finally:
        await _close_cms_client(client)

    await asyncio.to_thread(
        upsert_cms_connection,
        project_id=project_id,
        user_id=current_user["id"],
        cms_type=body.cms_type.value,
        base_url=base_url,
        auth_method=auth_method,
        credentials=(
            {**credentials, "ps_version": str(health.get("ps_version") or "")}
            if body.cms_type.value == "prestashop"
            else credentials
        ),
        capabilities=health.get("capabilities") or [],
        seo_provider=health.get("seo_provider"),
        seo_provider_details=health.get("seo_provider_details") or {},
        companion_installed=bool(health.get("companion_installed")),
        companion_compatible=bool(health.get("companion_compatible")),
        companion_version=health.get("companion_version"),
        companion_capabilities=health.get("companion_capabilities") or [],
        companion_error=health.get("companion_error"),
    )
    return await asyncio.to_thread(_to_status_response, project_id)


@router.get("/status", response_model=CmsStatusResponse)
def cms_status(
    project_id: str,
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    ensure_user_has_access(current_user["id"], project_id)
    return _to_status_response(project_id)


@router.post("/companion/refresh", response_model=CmsStatusResponse)
async def cms_refresh_companion(
    project_id: str,
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    await asyncio.to_thread(ensure_user_has_access, current_user["id"], project_id)
    return await _refresh_wordpress_companion_status(project_id=project_id)


@router.get("/companion/download")
def cms_download_companion(
    project_id: str,
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    ensure_user_has_access(current_user["id"], project_id)
    try:
        payload = _build_wordpress_companion_zip()
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return StreamingResponse(
        BytesIO(payload),
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="smartgeo-companion.zip"'},
    )


@router.post("/sync", response_model=CmsSyncResponse)
async def cms_sync(
    project_id: str,
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    project = await asyncio.to_thread(ensure_user_has_access, current_user["id"], project_id)
    connection = await asyncio.to_thread(get_cms_connection, project_id)
    if connection is None or connection.get("status") == "DISCONNECTED":
        raise HTTPException(status_code=404, detail="CMS connection not found")

    credentials = await asyncio.to_thread(get_cms_credentials, project_id)
    if credentials is None:
        raise HTTPException(status_code=422, detail="CMS credentials are missing")

    base_url = str(connection.get("base_url") or "")
    client = build_cms_client_from_credentials(connection=connection, credentials=credentials)
    canonical_scheme, canonical_host = _canonical_mapping_site(
        str(project.get("base_url") or ""),
        str(connection.get("base_url") or ""),
    )
    pages_map = await asyncio.to_thread(
        _project_pages_map,
        project_id,
        canonical_scheme=canonical_scheme,
        canonical_host=canonical_host,
    )
    total_wp = 0
    matched = 0
    updated = 0
    unmatched = 0

    try:
        cms_type = str(connection.get("cms_type") or "wordpress")
        resources, warnings = await _sync_resources(
            client,
            cms_type=cms_type,
            connection_capabilities=[
                *list(connection.get("capabilities") or []),
                *list(connection.get("companion_capabilities") or []),
            ],
        )
        total_wp = len(resources)
        for resource_type, resource in resources:
            mapping_fields = _extract_mapping_fields(
                resource,
                resource_type,
                cms_type=cms_type,
                base_url=base_url,
                client=client,
            )
            resource_url = str(mapping_fields.get("url") or "")
            if not resource_url:
                unmatched += 1
                continue
            page_id = pages_map.get(
                _mapping_lookup_url(
                    resource_url,
                    canonical_scheme=canonical_scheme,
                    canonical_host=canonical_host,
                )
            )
            if not page_id:
                unmatched += 1
                continue
            matched += 1
            await asyncio.to_thread(
                upsert_cms_mapping,
                project_id=project_id,
                page_id=page_id,
                mapping=mapping_fields,
                sync_status="SYNCED",
            )
            await asyncio.to_thread(
                _update_page_features_with_cms_data,
                project_id=project_id,
                page_id=page_id,
                mapping_fields=mapping_fields,
            )
            updated += 1

        seo_provider_info = (
            await client.detect_seo_provider()
            if callable(getattr(client, "detect_seo_provider", None))
            else {
                "seo_provider": connection.get("seo_provider"),
                "seo_provider_details": connection.get("seo_provider_details") or {},
            }
        )
        await asyncio.to_thread(
            set_cms_sync_result,
            project_id=project_id,
            success=True,
            seo_provider=seo_provider_info.get("seo_provider"),
            seo_provider_details=seo_provider_info.get("seo_provider_details") or {},
        )
        return CmsSyncResponse(total_wp=total_wp, matched=matched, updated=updated, unmatched=unmatched, warnings=warnings)
    except Exception as exc:  # noqa: BLE001
        sync_error = str(exc).strip() or type(exc).__name__
        await asyncio.to_thread(set_cms_sync_result, project_id=project_id, success=False, sync_error=sync_error)
        raise HTTPException(status_code=502, detail=f"CMS sync failed: {sync_error}") from exc
    finally:
        await _close_cms_client(client)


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
    await asyncio.to_thread(ensure_user_has_access, current_user["id"], project_id)
    mapping = await asyncio.to_thread(get_cms_mapping_by_page, project_id=project_id, page_id=page_id)
    if mapping is None:
        raise HTTPException(status_code=404, detail="No CMS mapping found for page")

    connection = await asyncio.to_thread(get_cms_connection, project_id)
    credentials = await asyncio.to_thread(get_cms_credentials, project_id)
    if connection is None or credentials is None:
        raise HTTPException(status_code=404, detail="CMS connection not found")

    client = build_cms_client_from_credentials(connection=connection, credentials=credentials)
    try:
        resource = await client.get_resource(
            resource_type=str(mapping.get("cms_resource_type") or "page"),
            resource_id=str(mapping.get("cms_resource_id") or ""),
        )
        approved_actions = await asyncio.to_thread(
            list_actions,
            project_id=project_id,
            status="APPROVED",
            limit=1000,
            offset=0,
        )
        approved_for_page = [action for action in approved_actions if action.get("page_id") == page_id]
        enriched_actions: list[dict[str, Any]] = []
        for action in approved_for_page:
            enriched = dict(action)
            enriched["write_policy"] = resolve_action_write_policy(
                action=action,
                cms_type=str(connection.get("cms_type") or "wordpress"),
                resource_type=str(mapping.get("cms_resource_type") or "page"),
                cms_connection=connection,
                cms_client=client,
            )
            enriched_actions.append(enriched)

        companion_seo_current: dict[str, Any] | None = None
        if any(
            str((item.get("write_policy") or {}).get("write_target") or "").startswith("companion_seo_")
            for item in enriched_actions
        ) and callable(getattr(client, "get_companion_seo", None)):
            companion_seo_current = await client.get_companion_seo(
                resource_type=str(mapping.get("cms_resource_type") or "page"),
                resource_id=str(mapping.get("cms_resource_id") or ""),
            )

        preview = generate_preview(
            cms_current=resource,
            approved_actions=enriched_actions,
            companion_seo_current=companion_seo_current,
        )
        now = datetime.now(timezone.utc)
        last_sync_at = parse_datetime_optional(connection.get("last_sync_at"))
        connection_updated_at = parse_datetime_optional(connection.get("updated_at"))
        preview["metadata"] = {
            "page_id": page_id,
            "cms_resource_type": mapping.get("cms_resource_type"),
            "cms_resource_id": mapping.get("cms_resource_id"),
            "warnings": preview.get("warnings") or [],
            "last_sync_at": last_sync_at,
            "connection_updated_at": connection_updated_at,
            "seo_provider": connection.get("seo_provider"),
            "companion_version": connection.get("companion_version"),
            "companion_installed": bool(connection.get("companion_installed")),
            "companion_compatible": bool(connection.get("companion_compatible")),
            "stale_sync": bool(last_sync_at and last_sync_at < now - timedelta(days=7)),
            "stale_provider": bool(connection_updated_at and connection_updated_at < now - timedelta(days=7)),
        }
        return CmsPreviewResponse(**preview)
    finally:
        await _close_cms_client(client)


@router.delete("/disconnect")
def cms_disconnect(
    project_id: str,
    current_user: dict = Depends(get_current_user),
    _: int = Depends(rate_limit_current_user),
):
    ensure_user_has_access(current_user["id"], project_id)
    disconnect_cms_connection(project_id)
    return {"status": "DISCONNECTED"}
