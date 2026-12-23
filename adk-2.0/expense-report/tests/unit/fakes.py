"""A scripted model and a fake InputLayer: the tests need no key and cost nothing."""

import json
from collections.abc import AsyncGenerator
from typing import Any

import httpx
from google.adk.models import BaseLlm, LlmRequest, LlmResponse
from google.genai import types
from pydantic import Field

from app.inputlayer import InputLayerClient


class ScriptedModel(BaseLlm):
    model: str = "scripted"
    replies: list[Any]
    requests: list[Any] = Field(default_factory=list)

    async def generate_content_async(
        self, llm_request: LlmRequest, stream: bool = False
    ) -> AsyncGenerator[LlmResponse, None]:
        self.requests.append(llm_request.model_copy(deep=True))
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        part = types.Part(text=reply) if isinstance(reply, str) else reply
        yield LlmResponse(content=types.Content(role="model", parts=[part]))


class FakeInputLayer:
    """Answers the MCP tools over HTTP with the rules of the server."""

    def __init__(self):
        self.created: list[dict] = []
        self.interviews: dict[int, dict] = {}
        self.calls: list[str] = []

    def client(self) -> InputLayerClient:
        return InputLayerClient(transport=httpx.MockTransport(self._handle))

    def answer(self, status: str = "completed", **answers: Any) -> int:
        """The person answers the last interview."""
        interview_id = 100 + len(self.created)
        found = [
            {"label": label, "answer": value, "text": str(value), "question": "?"}
            for label, value in answers.items()
        ]
        self.interviews[interview_id] |= {"status": status, "answers": found}
        return interview_id

    def expire_claim(self, interview_id: int) -> None:
        self.interviews[interview_id]["code"] = None

    def _handle(self, request: httpx.Request) -> httpx.Response:
        params = json.loads(request.content)["params"]
        arguments = params["arguments"]
        tool = params["name"].removesuffix("_interview_request")
        self.calls.append(tool)
        content = getattr(self, f"_{tool}")(**arguments)
        result = {"structuredContent": content, "isError": "error" in content}
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "result": result})

    def _create(self, **arguments: Any) -> dict:
        self.created.append(arguments)
        interview_id = 100 + len(self.created)
        self.interviews[interview_id] = {
            "status": "pending",
            "client_reference": arguments["client_reference"],
            "code": None,
            "attempt": 0,
            "finished": False,
        }
        url = f"https://form.example/{interview_id}"
        return {"id": interview_id, "interviews": [{"interview_url": url}]}

    def _claim(self, id: int) -> dict:
        interview = self.interviews[id]
        refused = {"id": id, "claimed": False}
        if interview["status"] not in ("completed", "expired"):
            return refused | {"reason": "not_ready"}
        if interview["finished"]:
            return refused | {"reason": "finished"}
        if interview["code"]:
            return refused | {"reason": "already_claimed"}
        interview["attempt"] += 1
        interview["code"] = f"code-{interview['attempt']}"
        shown = {k: interview[k] for k in ("status", "client_reference", "answers")}
        return {"id": id, "claimed": True, "claim_code": interview["code"], **shown}

    def _finish(self, id: int, claim_code: str) -> dict:
        if self.interviews[id]["code"] != claim_code:
            return {"error": "invalid_claim"}
        self.interviews[id]["finished"] = True
        return {"id": id, "finished": True}

    def _release(self, id: int, claim_code: str) -> dict:
        if self.interviews[id]["code"] != claim_code:
            return {"error": "invalid_claim"}
        self.interviews[id]["code"] = None
        return {"id": id, "released": True}
