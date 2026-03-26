from __future__ import annotations

from typing import Any
from xml.dom import minidom
from xml.etree import ElementTree as ET

import httpx

from app.services.utils import parse_datetime_optional


TIMEOUT_SECONDS = 20.0
MAX_PER_PAGE = 100
CMS_ENDPOINT_CANDIDATES = ("content_management_system", "cms_pages")


def _parse_optional_int(value: str | int | None) -> int | None:
    if value in (None, ""):
        return None
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed > 0 else None


class PrestaShopClient:
    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        language_id: str | int | None = None,
        shop_id: str | int | None = None,
        ps_version: str | None = None,
    ):
        parsed = httpx.URL(base_url if "://" in base_url else f"https://{base_url}")
        self.base_url = f"{parsed.scheme}://{parsed.host}".rstrip("/")
        self.api_url = f"{self.base_url}/api"
        self.auth = (api_key, "")
        self.language_id = _parse_optional_int(language_id)
        self.shop_id = _parse_optional_int(shop_id)
        self.ps_version = (ps_version or "").strip() or None
        self._cms_endpoint: str | None = None
        self._client: httpx.AsyncClient | None = None

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=TIMEOUT_SECONDS)
        return self._client

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def __aenter__(self) -> PrestaShopClient:
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        await self.aclose()

    async def _request_xml(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        content: bytes | None = None,
    ) -> tuple[str, httpx.Response]:
        query = dict(params or {})
        if self.shop_id is not None and "id_shop" not in query:
            query["id_shop"] = str(self.shop_id)

        headers = {"Accept": "application/xml"}
        if content is not None:
            headers["Content-Type"] = "application/xml; charset=utf-8"

        client = self._get_client()
        response = await client.request(
            method,
            f"{self.api_url}{path}",
            params=query,
            content=content,
            headers=headers,
            auth=self.auth,
        )
        if response.status_code >= 400:
            detail = self._extract_error_detail(response.text)
            raise RuntimeError(f"PrestaShop API error {response.status_code}: {detail}")
        return response.text, response

    async def test_connection(self) -> dict[str, Any]:
        if httpx.URL(self.base_url).scheme != "https":
            raise ValueError("PrestaShop requires HTTPS")

        languages_xml, _ = await self._request_xml(
            "GET",
            "/languages",
            params={"display": "full", "limit": "0,10"},
        )
        if self.language_id is None:
            self.language_id = self._detect_language_id(languages_xml)

        try:
            shops_xml, _ = await self._request_xml(
                "GET",
                "/shops",
                params={"display": "full", "limit": "0,10"},
            )
            if self.shop_id is None:
                self.shop_id = self._detect_shop_id(shops_xml)
        except RuntimeError:
            pass

        if not self.ps_version:
            try:
                self.ps_version = await self._detect_version()
            except RuntimeError:
                self.ps_version = None

        await self._request_xml("GET", "/products", params={"display": "[id]", "limit": "0,1"})
        cms_endpoint = await self._resolve_cms_endpoint()
        await self._request_xml("GET", f"/{cms_endpoint}", params={"display": "[id]", "limit": "0,1"})

        return {
            "connected": True,
            "user": self.base_url,
            "ps_version": self.ps_version,
            "capabilities": [
                "read_products",
                "read_cms_pages",
                "write_products",
                "write_cms_pages",
                f"prestashop_{self.ps_version or 'unknown'}",
            ],
        }

    async def list_products(self, *, page: int = 1, per_page: int = MAX_PER_PAGE) -> list[dict[str, Any]]:
        offset = max(0, (page - 1) * per_page)
        xml_text, _ = await self._request_xml(
            "GET",
            "/products",
            params={"display": "full", "limit": f"{offset},{per_page}"},
        )
        return self._parse_resource_list(xml_text, resource_tag="product", resource_type="product")

    async def list_pages(self, *, page: int = 1, per_page: int = MAX_PER_PAGE) -> list[dict[str, Any]]:
        offset = max(0, (page - 1) * per_page)
        endpoint = await self._resolve_cms_endpoint()
        xml_text, _ = await self._request_xml(
            "GET",
            f"/{endpoint}",
            params={"display": "full", "limit": f"{offset},{per_page}"},
        )
        return self._parse_resource_list(xml_text, resource_tag=endpoint.rstrip("s"), resource_type="cms_page")

    async def get_resource(self, resource_type: str, resource_id: str) -> dict[str, Any]:
        endpoint = await self._resource_endpoint(resource_type)
        xml_text, _ = await self._request_xml("GET", f"/{endpoint}/{int(resource_id)}")
        return self._parse_single_resource(xml_text, resource_type=resource_type)

    async def update_resource(self, resource_type: str, resource_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        endpoint = await self._resource_endpoint(resource_type)
        xml_text, _ = await self._request_xml("GET", f"/{endpoint}/{int(resource_id)}")
        updated_xml = self._apply_updates_to_xml(xml_text, resource_type=resource_type, payload=payload)
        await self._request_xml("PUT", f"/{endpoint}/{int(resource_id)}", content=updated_xml)
        return await self.get_resource(resource_type, resource_id)

    def extract_mapping_fields(self, resource: dict[str, Any], resource_type: str) -> dict[str, Any]:
        resource_id = str(resource.get("id") or "")
        slug = str(resource.get("slug") or "")
        resource_url = str(resource.get("url") or "")
        if not resource_url and resource_type == "product" and resource_id and slug:
            resource_url = f"{self.base_url}/{resource_id}-{slug}.html"
        elif not resource_url and resource_type == "cms_page" and resource_id and slug:
            resource_url = f"{self.base_url}/content/{resource_id}-{slug}"

        return {
            "cms_type": "prestashop",
            "cms_resource_type": resource_type,
            "cms_resource_id": resource_id,
            "cms_resource_slug": slug,
            "cms_title": str(resource.get("title") or ""),
            "cms_updated_at": parse_datetime_optional(resource.get("updated_at")),
            "url": resource_url,
        }

    async def _resource_endpoint(self, resource_type: str) -> str:
        if resource_type == "product":
            return "products"
        if resource_type == "cms_page":
            return await self._resolve_cms_endpoint()
        raise ValueError(f"Unsupported PrestaShop resource type: {resource_type}")

    async def _resolve_cms_endpoint(self) -> str:
        if self._cms_endpoint:
            return self._cms_endpoint
        for endpoint in CMS_ENDPOINT_CANDIDATES:
            try:
                await self._request_xml("GET", f"/{endpoint}", params={"display": "[id]", "limit": "0,1"})
            except RuntimeError as exc:
                if "404" in str(exc):
                    continue
                raise
            self._cms_endpoint = endpoint
            return endpoint
        raise RuntimeError("PrestaShop CMS endpoint not found")

    async def _detect_version(self) -> str | None:
        xml_text, _ = await self._request_xml(
            "GET",
            "/configurations",
            params={"display": "full", "filter[name]": "[PS_VERSION_DB]", "limit": "0,1"},
        )
        root = ET.fromstring(xml_text)
        for node in root.findall(".//configuration"):
            name = self._element_text(node.find("name"))
            if name == "PS_VERSION_DB":
                return self._element_text(node.find("value")) or None
        return None

    def _parse_resource_list(self, xml_text: str, *, resource_tag: str, resource_type: str) -> list[dict[str, Any]]:
        root = ET.fromstring(xml_text)
        items: list[dict[str, Any]] = []
        for node in root.findall(f".//{resource_tag}"):
            items.append(self._normalize_resource(node, resource_type=resource_type))
        return items

    def _parse_single_resource(self, xml_text: str, *, resource_type: str) -> dict[str, Any]:
        resource_tag = "product" if resource_type == "product" else "content_management_system"
        root = ET.fromstring(xml_text)
        node = root.find(f".//{resource_tag}")
        if node is None and resource_type == "cms_page":
            node = root.find(".//cms_page")
        if node is None:
            raise RuntimeError(f"Invalid PrestaShop resource payload for {resource_type}")
        return self._normalize_resource(node, resource_type=resource_type)

    def _normalize_resource(self, node: ET.Element, *, resource_type: str) -> dict[str, Any]:
        resource_id = self._element_text(node.find("id"))
        slug = self._localized_text(node.find("link_rewrite"))
        meta_title = self._localized_text(node.find("meta_title"))
        name = self._localized_text(node.find("name"))
        title = meta_title or name
        content_field = "description" if resource_type == "product" else "content"
        content = self._localized_text(node.find(content_field))
        excerpt = self._localized_text(node.find("meta_description"))
        updated_at = self._element_text(node.find("date_upd"))
        if resource_type == "product" and resource_id and slug:
            url = f"{self.base_url}/{resource_id}-{slug}.html"
        elif resource_id and slug:
            url = f"{self.base_url}/content/{resource_id}-{slug}"
        else:
            url = ""

        return {
            "id": resource_id,
            "title": title,
            "content": content,
            "excerpt": excerpt,
            "meta": {"_yoast_wpseo_metadesc": excerpt} if excerpt else {},
            "modified_gmt": updated_at,
            "updated_at": updated_at,
            "slug": slug,
            "url": url,
            "resource_type": resource_type,
        }

    def _localized_text(self, node: ET.Element | None) -> str:
        if node is None:
            return ""
        languages = node.findall("language")
        if not languages:
            return self._element_text(node)
        selected = None
        if self.language_id is not None:
            for child in languages:
                if _parse_optional_int(child.attrib.get("id")) == self.language_id:
                    selected = child
                    break
        if selected is None and languages:
            selected = languages[0]
        return self._element_text(selected)

    @staticmethod
    def _element_text(node: ET.Element | None) -> str:
        if node is None:
            return ""
        return "".join(node.itertext()).strip()

    def _detect_language_id(self, xml_text: str) -> int | None:
        root = ET.fromstring(xml_text)
        for node in root.findall(".//language"):
            if self._element_text(node.find("is_default")) == "1":
                return _parse_optional_int(self._element_text(node.find("id")))
        for node in root.findall(".//language"):
            value = _parse_optional_int(self._element_text(node.find("id")))
            if value is not None:
                return value
        return None

    def _detect_shop_id(self, xml_text: str) -> int | None:
        root = ET.fromstring(xml_text)
        for node in root.findall(".//shop"):
            value = _parse_optional_int(self._element_text(node.find("id")))
            if value is not None:
                return value
        return None

    def _apply_updates_to_xml(self, xml_text: str, *, resource_type: str, payload: dict[str, Any]) -> bytes:
        dom = minidom.parseString(xml_text.encode("utf-8"))
        resource_tag = "product" if resource_type == "product" else "content_management_system"
        resource_nodes = dom.getElementsByTagName(resource_tag)
        if not resource_nodes and resource_type == "cms_page":
            resource_nodes = dom.getElementsByTagName("cms_page")
        if not resource_nodes:
            raise RuntimeError(f"Invalid PrestaShop resource document for {resource_type}")
        resource_node = resource_nodes[0]

        field_updates: dict[str, tuple[str, bool]] = {}
        if "title" in payload:
            field_updates["meta_title"] = (str(payload["title"] or ""), False)
        if "content" in payload:
            field_updates["description" if resource_type == "product" else "content"] = (str(payload["content"] or ""), True)
        if "excerpt" in payload:
            field_updates["meta_description"] = (str(payload["excerpt"] or ""), False)
        meta_payload = payload.get("meta")
        if isinstance(meta_payload, dict):
            description = meta_payload.get("_yoast_wpseo_metadesc") or meta_payload.get("rank_math_description")
            if description is not None:
                field_updates["meta_description"] = (str(description), False)

        if not field_updates:
            return xml_text.encode("utf-8")

        for field_name, (value, use_cdata) in field_updates.items():
            self._set_localized_value(dom, resource_node, field_name, value, use_cdata=use_cdata)

        return dom.toxml(encoding="utf-8")

    def _set_localized_value(
        self,
        dom: minidom.Document,
        resource_node: minidom.Element,
        field_name: str,
        value: str,
        *,
        use_cdata: bool,
    ) -> None:
        field_nodes = [node for node in resource_node.childNodes if getattr(node, "tagName", None) == field_name]
        if not field_nodes:
            raise RuntimeError(f"PrestaShop field not found in resource XML: {field_name}")
        field_node = field_nodes[0]

        language_nodes = [node for node in field_node.childNodes if getattr(node, "tagName", None) == "language"]
        if language_nodes:
            target = None
            if self.language_id is not None:
                for node in language_nodes:
                    if _parse_optional_int(node.getAttribute("id")) == self.language_id:
                        target = node
                        break
            if target is None:
                target = language_nodes[0]
            self._replace_node_text(dom, target, value, use_cdata=use_cdata)
            return

        self._replace_node_text(dom, field_node, value, use_cdata=use_cdata)

    @staticmethod
    def _replace_node_text(dom: minidom.Document, node: minidom.Element, value: str, *, use_cdata: bool) -> None:
        while node.firstChild is not None:
            node.removeChild(node.firstChild)
        if use_cdata:
            node.appendChild(dom.createCDATASection(value))
        else:
            node.appendChild(dom.createTextNode(value))

    @staticmethod
    def _extract_error_detail(xml_text: str) -> str:
        try:
            root = ET.fromstring(xml_text)
        except ET.ParseError:
            return xml_text.strip()[:200] or "Unknown error"
        messages: list[str] = []
        for node in root.findall(".//message"):
            text = "".join(node.itertext()).strip()
            if text:
                messages.append(text)
        if messages:
            return "; ".join(messages)
        return "".join(root.itertext()).strip()[:200] or "Unknown error"
