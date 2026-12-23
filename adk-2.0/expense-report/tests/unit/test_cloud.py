"""The two services of Cloud Run."""

import hashlib
import hmac
import json
import time
from types import SimpleNamespace

import httpx
import pytest

pytest.importorskip("fastapi")
pytest.importorskip("google.cloud.tasks_v2")

from app import server, webhook
from app.inputlayer import InterviewRefused, RateLimited
from app.run import AlreadyClaimed

SECRET = "whsec_test"
AGENT_URL = "https://agent.example"
NOTICE = json.dumps(
    {"event": "interview_request.completed", "data": {"interview_request_id": 101}}
).encode()


def http(app) -> httpx.AsyncClient:
    transport = httpx.ASGITransport(app=app)
    return httpx.AsyncClient(transport=transport, base_url="http://test")


def signed(body: bytes = NOTICE, secret: str = SECRET, age: int = 0) -> dict:
    timestamp = str(int(time.time()) - age)
    message = timestamp.encode() + b"." + body
    digest = hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()
    return {
        "X-InputLayer-Timestamp": timestamp,
        "X-InputLayer-Signature": f"sha256={digest}",
    }


@pytest.fixture
def queue(monkeypatch):
    created = []

    class Client:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def create_task(self, *, parent, task):
            created.append((parent, task))

    monkeypatch.setattr(webhook.tasks_v2, "CloudTasksAsyncClient", Client)
    monkeypatch.setenv("INPUTLAYER_WEBHOOK_SECRET", SECRET)
    monkeypatch.setenv("AGENT_URL", AGENT_URL)
    monkeypatch.setenv("TASKS_QUEUE", "projects/p/locations/l/queues/q")
    monkeypatch.setenv("QUEUE_SERVICE_ACCOUNT", "queue@p.example")
    return created


async def test_a_signed_notice_is_queued_for_the_private_service(queue):
    async with http(webhook.app) as client:
        response = await client.post(
            "/inputlayer-webhook", content=NOTICE, headers=signed()
        )

    assert response.status_code == 200
    [(parent, task)] = queue
    assert parent == "projects/p/locations/l/queues/q"
    assert task.http_request.url == f"{AGENT_URL}/interviews/101/resume"
    assert task.http_request.oidc_token.audience == AGENT_URL
    assert task.http_request.oidc_token.service_account_email == "queue@p.example"
    assert task.dispatch_deadline.total_seconds() == 900


@pytest.mark.parametrize(
    "headers",
    [{}, signed(secret="other"), signed(body=b"{}"), signed(age=301)],
    ids=["unsigned", "other secret", "other body", "old"],
)
async def test_any_other_notice_is_refused(queue, headers):
    async with http(webhook.app) as client:
        response = await client.post(
            "/inputlayer-webhook", content=NOTICE, headers=headers
        )
    assert response.status_code == 401
    assert queue == []


async def test_an_empty_secret_accepts_nothing(queue, monkeypatch):
    monkeypatch.setenv("INPUTLAYER_WEBHOOK_SECRET", "")
    async with http(webhook.app) as client:
        response = await client.post(
            "/inputlayer-webhook", content=NOTICE, headers=signed(secret="")
        )
    assert response.status_code == 401


def test_the_public_service_has_a_single_route():
    assert [route.path for route in webhook.app.routes] == ["/inputlayer-webhook"]


@pytest.mark.parametrize(
    ("result", "status"),
    [
        ({"said": "Done."}, 200),
        (None, 200),
        (AlreadyClaimed("finished"), 200),
        (InterviewRefused({"error": "not_found"}), 200),
        (AlreadyClaimed("already_claimed"), 503),
        (RateLimited(60), 503),
    ],
    ids=[
        "resumed",
        "not ready",
        "finished",
        "unknown",
        "being resumed",
        "rate limited",
    ],
)
async def test_the_queue_only_comes_back_when_there_is_work_left(
    monkeypatch, result, status
):
    async def resume(interview_id):
        if isinstance(result, Exception):
            raise result
        return result

    runner = SimpleNamespace(resume=resume)
    monkeypatch.setattr(server.app.state, "runner", runner, raising=False)
    async with http(server.app) as client:
        response = await client.post("/interviews/101/resume")
    assert response.status_code == status


async def test_shows_the_report_or_the_link_that_still_waits(monkeypatch):
    async def report(session_id):
        return "<h1>Report</h1>" if session_id == "done" else None

    async def interview_url(session_id):
        return "https://form.example/102"

    runner = SimpleNamespace(report=report, interview_url=interview_url)
    monkeypatch.setattr(server.app.state, "runner", runner, raising=False)
    async with http(server.app) as client:
        done = await client.get("/reports/done")
        waiting = await client.get("/reports/waiting")
    assert (done.text, done.headers["content-type"]) == (
        "<h1>Report</h1>",
        "text/html; charset=utf-8",
    )
    assert waiting.status_code == 404
    assert waiting.json()["detail"] == {
        "status": "waiting",
        "interview_url": "https://form.example/102",
    }
