"""A scripted model and a fake InputLayer: the tests need no key and cost nothing."""

import json
from collections.abc import AsyncGenerator
from typing import Any

import httpx
from google.adk.models import BaseLlm, LlmRequest, LlmResponse
from google.genai import types
from pydantic import Field

from app.inputlayer.client import InputLayerClient


class ScriptedModel(BaseLlm):
    model: str = "scripted"
    replies: list[Any]
    requests: list[Any] = Field(default_factory=list)

    async def generate_content_async(
        self, llm_request: LlmRequest, stream: bool = False
    ) -> AsyncGenerator[LlmResponse, None]:
        self.requests.append(llm_request)
        reply = self.replies.pop(0)
        part = types.Part(text=reply) if isinstance(reply, str) else reply
        yield LlmResponse(content=types.Content(role="model", parts=[part]))


class FakeInputLayer:
    """Answers the two MCP tools over HTTP, as the server does."""

    def __init__(self):
        self.created: list[dict] = []
        self.interviews: dict[int, dict] = {}
        self.refusals: list[dict] = []
        self.rate_limited = 0

    def client(self) -> InputLayerClient:
        return InputLayerClient("idx_test", transport=httpx.MockTransport(self._handle))

    def finish(self, interview_id: int, status: str = "completed", **answers: Any):
        self.interviews[interview_id] = {
            "id": interview_id,
            "status": status,
            "answers": [{"label": k, "answer": v} for k, v in answers.items()],
        }

    def _handle(self, request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer idx_test"
        if self.rate_limited:
            self.rate_limited -= 1
            return httpx.Response(429, headers={"Retry-After": "7"}, json={})
        params = json.loads(request.content)["params"]
        if params["name"] == "get_interview_request":
            return self._result(self.interviews[params["arguments"]["id"]])
        if self.refusals:
            return self._result(self.refusals.pop(0), is_error=True)
        self.created.append(params["arguments"])
        interview_id = 100 + len(self.created)
        self.interviews[interview_id] = {"id": interview_id, "status": "pending"}
        url = f"https://form.example/{interview_id}"
        if "respondent" in params["arguments"]:  # as the server does
            interviews = [{"name": "Interview", "interview_url": url}]
            return self._result({"id": interview_id, "interviews": interviews})
        return self._result({"id": interview_id, "interview_url": url})

    @staticmethod
    def _result(content: dict, is_error: bool = False) -> httpx.Response:
        result = {"structuredContent": content, "isError": is_error}
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "result": result})
