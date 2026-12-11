"""HTTP client for the collab2 admin Flask API (internal Docker network)."""

from __future__ import annotations

import os
from typing import Any

import httpx


class AdminApiError(Exception):
    def __init__(self, status_code: int, body: Any):
        self.status_code = status_code
        self.body = body
        super().__init__(f"admin API error {status_code}: {body}")


class AdminClient:
    def __init__(self, base_url: str | None = None, timeout: float = 30.0):
        raw = (base_url or os.getenv("ADMIN_URL", "http://admin")).rstrip("/")
        # Accept both http://admin and http://admin/api
        if raw.endswith("/api"):
            self.base_url = raw
        else:
            self.base_url = f"{raw}/api"
        self._client = httpx.AsyncClient(timeout=timeout)

    async def aclose(self) -> None:
        await self._client.aclose()

    async def post(self, endpoint: str, payload: dict[str, Any]) -> Any:
        path = endpoint if endpoint.startswith("/") else f"/{endpoint}"
        url = f"{self.base_url}{path}"
        response = await self._client.post(url, json=payload)
        try:
            body = response.json()
        except ValueError:
            body = {"error": response.text}
        if response.status_code >= 400:
            raise AdminApiError(response.status_code, body)
        return body


def resolve_access_key(access_key: str | None = None) -> str:
    key = access_key or os.getenv("DEFAULT_ACCESS_KEY") or os.getenv("ACCESS_KEY")
    if not key:
        raise ValueError(
            "accessKey is required: pass it as a tool argument or set DEFAULT_ACCESS_KEY"
        )
    return key
