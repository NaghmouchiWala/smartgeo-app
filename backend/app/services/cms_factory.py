from __future__ import annotations

from typing import Any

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
) -> Any:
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
