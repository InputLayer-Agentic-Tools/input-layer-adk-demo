"""Calls the InputLayer MCP server.

The server is stateless, so a tool call is a single JSON-RPC POST. An MCP client library
works too, but opens a session (about four requests) for each call.
"""

import os
from typing import Any

import httpx

DEFAULT_URL = "https://api.input-layer.com/mcp"


class InterviewRefused(Exception):
    """InputLayer refused the call. `payload` tells what is wrong and how to fix it."""

    def __init__(self, payload: dict[str, Any]):
        self.payload = payload
        super().__init__(str(payload))


class RateLimited(Exception):
    def __init__(self, retry_after: float):
        self.retry_after = retry_after
        super().__init__(f"Request limit reached, try again in {retry_after:.0f} s")


class InputLayerClient:
    def __init__(self, transport: httpx.AsyncBaseTransport | None = None):
        self.transport = transport

    async def create_interview(self, **arguments: Any) -> dict[str, Any]:
        """Returns `id` and `interviews`, with the link of each person."""
        return await self._call("create_interview_request", arguments)

    async def claim(self, interview_id: int) -> dict[str, Any]:
        """Asks to continue the work after an interview. Only one process gets it.

        With `claimed` true it brings the answers, your `client_reference` and the
        `claim_code`. With `claimed` false, `reason` says why.
        """
        return await self._call("claim_interview_request", {"id": interview_id})

    async def finish(self, interview_id: int, claim_code: str) -> None:
        """The work is done: nobody can claim this interview again."""
        await self._call(
            "finish_interview_request", {"id": interview_id, "claim_code": claim_code}
        )

    async def release(self, interview_id: int, claim_code: str) -> None:
        """The work failed: somebody can claim this interview again at once."""
        await self._call(
            "release_interview_request", {"id": interview_id, "claim_code": claim_code}
        )

    async def _call(self, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
        api_key = os.getenv("INPUTLAYER_API_KEY")
        if not api_key:
            raise RuntimeError("Set INPUTLAYER_API_KEY in .env")
        async with httpx.AsyncClient(transport=self.transport, timeout=30) as http:
            response = await http.post(
                os.getenv("INPUTLAYER_MCP_URL") or DEFAULT_URL,
                headers={
                    "Authorization": f"Bearer {api_key}",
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
