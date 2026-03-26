from __future__ import annotations

from datetime import datetime

import pytest

from app.services.cms_prestashop import PrestaShopClient


PRODUCT_XML = """
<prestashop>
  <product>
    <id>42</id>
    <meta_title>
      <language id="1">SEO Product Title</language>
    </meta_title>
    <name>
      <language id="1">Catalog Product Title</language>
    </name>
    <link_rewrite>
      <language id="1">demo-product</language>
    </link_rewrite>
    <meta_description>
      <language id="1">Meta description</language>
    </meta_description>
    <description>
      <language id="1"><![CDATA[<p>Body</p>]]></language>
    </description>
    <date_upd>2026-02-01 10:20:30</date_upd>
  </product>
</prestashop>
""".strip()


CMS_XML = """
<prestashop>
  <content_management_system>
    <id>9</id>
    <meta_title>
      <language id="1">About us</language>
    </meta_title>
    <link_rewrite>
      <language id="1">about-us</language>
    </link_rewrite>
    <meta_description>
      <language id="1">About meta</language>
    </meta_description>
    <content>
      <language id="1"><![CDATA[<p>About body</p>]]></language>
    </content>
    <date_upd>2026-02-01 10:20:30</date_upd>
  </content_management_system>
</prestashop>
""".strip()


def test_extract_mapping_fields_parses_prestashop_product():
    client = PrestaShopClient(base_url="https://shop.example.com", api_key="token", language_id=1)
    resource = client._parse_single_resource(PRODUCT_XML, resource_type="product")

    mapping = client.extract_mapping_fields(resource, "product")
    assert mapping["cms_type"] == "prestashop"
    assert mapping["cms_resource_type"] == "product"
    assert mapping["cms_resource_id"] == "42"
    assert mapping["cms_title"] == "SEO Product Title"
    assert mapping["url"] == "https://shop.example.com/42-demo-product.html"
    assert isinstance(mapping["cms_updated_at"], datetime)


@pytest.mark.anyio
async def test_get_resource_rejects_unsupported_type():
    client = PrestaShopClient(base_url="https://shop.example.com", api_key="token", language_id=1)

    with pytest.raises(ValueError):
        await client.get_resource("article", "1")


def test_parse_cms_page_exposes_preview_fields():
    client = PrestaShopClient(base_url="https://shop.example.com", api_key="token", language_id=1)
    resource = client._parse_single_resource(CMS_XML, resource_type="cms_page")

    assert resource["title"] == "About us"
    assert resource["content"] == "<p>About body</p>"
    assert resource["excerpt"] == "About meta"
    assert resource["meta"]["_yoast_wpseo_metadesc"] == "About meta"
    assert resource["slug"] == "about-us"


def test_update_xml_wraps_html_in_cdata():
    client = PrestaShopClient(base_url="https://shop.example.com", api_key="token", language_id=1)
    payload = {"content": "<div><strong>Updated</strong></div>"}

    updated_xml = client._apply_updates_to_xml(PRODUCT_XML, resource_type="product", payload=payload).decode("utf-8")

    assert "<![CDATA[<div><strong>Updated</strong></div>]]>" in updated_xml


@pytest.mark.anyio
async def test_client_reuses_async_client_and_closes_cleanly():
    client = PrestaShopClient(base_url="https://shop.example.com", api_key="token", language_id=1)

    first = client._get_client()
    second = client._get_client()

    assert first is second
    await client.aclose()
    assert client._client is None
