"""Tests of app/inputlayer, identical in every demo."""

import asyncio
import hashlib
import hmac
import json
import time
from types import SimpleNamespace

import httpx
import pytest
from fakes import FakeInputLayer
from fastapi import FastAPI

from app.inputlayer import store as store_module
from app.inputlayer import webhook
from app.inputlayer.bridge import InterviewBridge
from app.inputlayer.client import InterviewRefused, RateLimited
from app.inputlayer.store import Pending, PendingStore

SECRET = "test-secret"


def pending(interview_id: int = 1) -> Pending:
    return Pending(interview_id, "u", "s", "call-1", "request_interview")


@pytest.fixture
async def store(tmp_path):
    store = PendingStore(f"sqlite+aiosqlite:///{tmp_path}/test.db")
    yield store
    await store.close()


@pytest.fixture
def inputlayer():
    return FakeInputLayer()


@pytest.fixture
def bridge(store, inputlayer, monkeypatch):
    """A bridge whose agent only records that it was resumed."""
    bridge = InterviewBridge(None, store, inputlayer.client())
    bridge.resumed = []

    async def run(user_id, session_id, message):
        bridge.resumed.append(message.parts[0].function_response)
        return "resumed"

    monkeypatch.setattr(bridge, "_run", run)
    return bridge


class TestClient:
    async def test_returns_the_structured_content(self, inputlayer):
        interview = await inputlayer.client().create_interview(title="T", questions=[])
        assert interview["id"] == 101
        assert inputlayer.created == [{"title": "T", "questions": []}]

    async def test_raises_the_problems_of_a_refused_request(self, inputlayer):
        refusal = {"error": "invalid_request", "problems": [{"path": "title"}]}
        inputlayer.refusals.append(refusal)
        with pytest.raises(InterviewRefused) as error:
            await inputlayer.client().create_interview(title="")
        assert error.value.payload == refusal

    async def test_tells_how_long_to_wait_after_a_429(self, inputlayer):
        inputlayer.rate_limited = 1
        with pytest.raises(RateLimited) as error:
            await inputlayer.client().get_interview(1)
        assert error.value.retry_after == 7


class TestStore:
    async def test_only_one_caller_claims(self, store):
        await store.save(pending())
        claims = await asyncio.gather(*(store.claim(1) for _ in range(5)))
        assert [c for c in claims if c] == [pending()]

    async def test_saving_again_does_not_reopen_a_finished_interview(self, store):
        await store.save(pending())
        await store.finish(1)
        await store.save(pending())
        assert await store.waiting() == []

    async def test_released_interview_waits_again(self, store):
        await store.save(pending())
        await store.claim(1)
        assert await store.waiting() == []
        await store.release(1)
        assert await store.waiting() == [1]

    async def test_claim_of_a_dead_process_expires(self, store, monkeypatch):
        await store.save(pending())
        await store.claim(1)
        monkeypatch.setattr(store_module, "CLAIM_SECONDS", -1)
        assert await store.claim(1) == pending()


class TestResume:
    async def test_sends_the_interview_to_the_paused_call_once(
        self, bridge, inputlayer
    ):
        await bridge.store.save(pending())
        inputlayer.finish(1, tax_id="123")

        replies = [await bridge.resume_if_answered(1) for _ in range(2)]

        assert replies == ["resumed", None]
        [response] = bridge.resumed
        assert (response.id, response.name) == ("call-1", "request_interview")
        assert response.response == inputlayer.interviews[1]

    @pytest.mark.parametrize("status", ["expired", "canceled"])
    async def test_an_interview_without_answers_also_resumes(
        self, bridge, inputlayer, status
    ):
        await bridge.store.save(pending())
        inputlayer.finish(1, status=status)

        assert await bridge.resume_if_answered(1) == "resumed"

        assert bridge.resumed[0].response["status"] == status
        assert await bridge.store.waiting() == []

    async def test_failure_puts_the_interview_back(
        self, bridge, inputlayer, monkeypatch
    ):
        async def fail(*args):
            raise RuntimeError("model is down")

        monkeypatch.setattr(bridge, "_run", fail)
        await bridge.store.save(pending())
        inputlayer.finish(1)

        with pytest.raises(RuntimeError):
            await bridge.resume_if_answered(1)

        assert await bridge.store.waiting() == [1]

    async def test_watch_waits_as_long_as_a_429_asks(
        self, bridge, inputlayer, monkeypatch
    ):
        delays = []

        async def sleep(seconds):
            delays.append(seconds)

        monkeypatch.setattr(asyncio, "sleep", sleep)
        await bridge.store.save(pending())
        inputlayer.finish(1)
        inputlayer.rate_limited = 1
        replies = []

        await bridge.watch(lambda *reply: replies.append(reply), interval=1)

        assert delays == [7]
        assert replies == [(1, "resumed")]

    async def test_check_looks_once_and_skips_who_did_not_answer(
        self, bridge, inputlayer
    ):
        await bridge.store.save(pending(1))
        await bridge.store.save(pending(2))
        inputlayer.finish(1, status="in_progress")
        inputlayer.finish(2)
        replies = []

        await bridge.check(lambda *reply: replies.append(reply))

        assert replies == [(2, "resumed")]
        assert await bridge.store.waiting() == [1]


class TestWebhook:
    @pytest.fixture
    async def http(self, bridge, monkeypatch):
        monkeypatch.setenv("INPUTLAYER_WEBHOOK_SECRET", SECRET)
        app = FastAPI()
        app.state = SimpleNamespace(bridge=bridge)
        app.include_router(webhook.router)
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://test"
        ) as http:
            yield http

    @staticmethod
    def signed(secret: str = SECRET, age: int = 0) -> dict:
        notice = {
            "event": "interview_request.completed",
            "data": {"interview_request_id": 1},
        }
        body = json.dumps(notice)
        timestamp = str(int(time.time()) - age)
        digest = hmac.new(
            secret.encode(), f"{timestamp}.{body}".encode(), hashlib.sha256
        ).hexdigest()
        headers = {
            "X-InputLayer-Timestamp": timestamp,
            "X-InputLayer-Signature": f"sha256={digest}",
        }
        return {"content": body, "headers": headers}

    async def test_repeated_notice_resumes_once(self, http, bridge, inputlayer):
        await bridge.store.save(pending())
        inputlayer.finish(1)
        for _ in range(2):
            response = await http.post("/inputlayer-webhook", **self.signed())
            assert response.status_code == 200
        assert len(bridge.resumed) == 1

    @pytest.mark.parametrize("notice", [{"secret": "other"}, {"age": 301}])
    async def test_refuses_a_wrong_or_old_signature(self, http, bridge, notice):
        response = await http.post("/inputlayer-webhook", **self.signed(**notice))
        assert response.status_code == 401
        assert bridge.resumed == []

    async def test_refuses_everything_without_a_secret(self, http, monkeypatch):
        monkeypatch.delenv("INPUTLAYER_WEBHOOK_SECRET")
        response = await http.post("/inputlayer-webhook", **self.signed(secret=""))
        assert response.status_code == 401
