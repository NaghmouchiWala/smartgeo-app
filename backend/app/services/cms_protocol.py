from __future__ import annotations

from typing import Any, Protocol


class CmsClientProtocol(Protocol):
    async def test_connection(self) -> dict[str, Any]: ...

    async def get_resource(self, resource_type: str, resource_id: str) -> dict[str, Any]: ...

    async def update_resource(
        self,
        resource_type: str,
        resource_id: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]: ...

    def extract_mapping_fields(self, resource: dict[str, Any], resource_type: str) -> dict[str, Any]: ...

    async def aclose(self) -> None: ...
