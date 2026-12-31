"""Calls the InputLayer MCP server.

The server is stateless, so a tool call is a single JSON-RPC POST. An MCP client
library works too, but opens a session (about four requests) for each call.
"""

import os
from typing import Any

import httpx

DEFAULT_URL = "https://api.input-layer.com/mcp"
FINAL_STATUSES = {"completed", "expired", "canceled"}


class InterviewRefused(Exception):
    """InputLayer refused the call. `payload` lists the problems and how to fix them."""

    def __init__(self, payload: dict[str, Any]):
        self.payload = payload
        super().__init__(payload.get("message", "InputLayer refused the request"))


class RateLimited(Exception):
    def __init__(self, retry_after: float):
        self.retry_after = retry_after
        super().__init__(f"Request limit reached, try again in {retry_after:.0f} s")


class InputLayerClient:
    def __init__(
        self,
        api_key: str | None = None,
        url: str | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.api_key = api_key or os.getenv("INPUTLAYER_API_KEY", "")
        self.url = url or os.getenv("INPUTLAYER_MCP_URL") or DEFAULT_URL
        self.transport = transport

    async def create_interview(self, **arguments: Any) -> dict[str, Any]:
        """Returns `id`, `interview_url`, `model_id` and `expires_at`."""
        return await self._call("create_interview_request", arguments)

    async def get_interview(self, interview_id: int) -> dict[str, Any]:
        """Returns `status` and, once it is in FINAL_STATUSES, `answers`."""
        return await self._call("get_interview_request", {"id": interview_id})

    async def _call(self, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
        if not self.api_key:
            raise RuntimeError("Set INPUTLAYER_API_KEY in .env")
        async with httpx.AsyncClient(transport=self.transport, timeout=30) as http:
            response = await http.post(
                self.url,
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Accept": "application/json, text/event-stream",
                },
                json={
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "tools/call",
                    "params": {"name": tool, "arguments": arguments},
                },
            )
        if response.status_code == 429:
            raise RateLimited(float(response.headers.get("Retry-After", 60)))
        response.raise_for_status()
        body = response.json()
        if "error" in body:
            raise RuntimeError(f"InputLayer: {body['error'].get('message')}")
        result = body["result"]
        if result.get("isError"):
            raise InterviewRefused(result["structuredContent"])
        return result["structuredContent"]


def interview_url(created: dict[str, Any]) -> str:
    """Link of a one-person interview. With a named respondent it comes in a list."""
    if "interviews" in created:
        return created["interviews"][0]["interview_url"]
    return created["interview_url"]
