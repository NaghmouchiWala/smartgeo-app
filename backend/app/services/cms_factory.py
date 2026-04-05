from __future__ import annotations

from typing import Any

from app.services.cms_demo import DemoWordPressClient
from app.services.cms_protocol import CmsClientProtocol
from app.services.cms_prestashop import PrestaShopClient
from app.services.cms_shopify import ShopifyClient
from app.services.cms_wordpress import WordPressClient, WordPressComClient, is_wordpress_com_host


def build_cms_client(
    *,
    cms_type: str,
    base_url: str,
    username: str = "",
    app_password: str = "",
    access_token: str = "",
    api_key: str = "",
    language_id: str = "",
    shop_id: str = "",
    ps_version: str = "",
) -> CmsClientProtocol:
    if cms_type == "shopify":
        return ShopifyClient(base_url=base_url, access_token=access_token)
    if cms_type == "prestashop":
        return PrestaShopClient(
            base_url=base_url,
            api_key=api_key,
            language_id=language_id,
            shop_id=shop_id,
            ps_version=ps_version,
        )
    if is_wordpress_com_host(base_url):
        return WordPressComClient(base_url=base_url, username=username, app_password=app_password)
    return WordPressClient(base_url=base_url, username=username, app_password=app_password)


def build_cms_client_from_credentials(
    *,
    connection: dict[str, Any],
    credentials: dict[str, Any],
) -> CmsClientProtocol:
    base_url = str(connection.get("base_url") or "")
    cms_type = str(connection.get("cms_type") or "wordpress")
    auth_method = str(connection.get("auth_method") or "")
    if cms_type == "wordpress" and auth_method == "demo_seed":
        return DemoWordPressClient(
            project_id=str(connection.get("project_id") or ""),
            base_url=base_url,
        )
    return build_cms_client(
        cms_type=cms_type,
        base_url=base_url,
        username=str(credentials.get("username") or ""),
        app_password=str(credentials.get("app_password") or ""),
        access_token=str(credentials.get("access_token") or ""),
        api_key=str(credentials.get("api_key") or ""),
        language_id=str(credentials.get("language_id") or ""),
        shop_id=str(credentials.get("shop_id") or ""),
        ps_version=str(credentials.get("ps_version") or ""),
    )
