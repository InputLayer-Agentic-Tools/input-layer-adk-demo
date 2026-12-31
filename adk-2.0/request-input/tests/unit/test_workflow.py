import json

import pytest
from fakes import FakeInputLayer, ScriptedModel
from google.adk.models import Gemini
from google.adk.runners import Runner
from google.adk.sessions.database_session_service import DatabaseSessionService

from app import agent, nodes
from app.inputlayer.bridge import InterviewBridge
from app.inputlayer.plugin import InterviewPlugin
from app.inputlayer.store import PendingStore


@pytest.fixture
def inputlayer(monkeypatch):
    fake = FakeInputLayer()
    monkeypatch.setattr(nodes, "InputLayerClient", fake.client)
    return fake


@pytest.fixture
def new_process(tmp_path, inputlayer):
    """Builds everything from the database file, as a new process would."""

    def build() -> InterviewBridge:
        url = f"sqlite+aiosqlite:///{tmp_path}/test.db"
        store = PendingStore(url)
        app = agent.app.model_copy(update={"plugins": [InterviewPlugin(store)]})
        runner = Runner(
            app=app,
            session_service=DatabaseSessionService(db_url=url),
            auto_create_session=True,
        )
        return InterviewBridge(runner, store, inputlayer.client())

    return build


def script(monkeypatch, *replies):
    model = ScriptedModel(replies=list(replies))
    # The Workflow holds a copy of the reviewer, so the class is patched.
    monkeypatch.setattr(
        Gemini,
        "generate_content_async",
        lambda self, request, stream=False: model.generate_content_async(request),
    )
    return model


@pytest.mark.parametrize("approved", [True, False])
async def test_waits_for_the_person_and_decides(
    monkeypatch, inputlayer, new_process, approved
):
    review = json.dumps({"approved": approved, "reason": "Because."})
    model = script(monkeypatch, review)

    said = await new_process().start("u", "s", "Acme")

    assert "https://form.example/101" in said
    assert inputlayer.created[0]["title"] == "Supplier registration: Acme"
    assert not model.requests
    assert await new_process().resume_if_answered(101) is None

    inputlayer.finish(101, tax_id="123", handles_personal_data=False)
    said = await new_process().resume_if_answered(101)

    assert said == f"Supplier {'approved' if approved else 'rejected'}. Because."
    assert "123" in str(model.requests[0].contents)
    assert len(inputlayer.created) == 1
    assert await new_process().store.waiting() == []


@pytest.mark.parametrize(
    "status, message",
    [("expired", "did not answer in time"), ("canceled", "was canceled")],
)
async def test_interview_without_answers_ends_without_the_model(
    monkeypatch, inputlayer, new_process, status, message
):
    model = script(monkeypatch)
    await new_process().start("u", "s", "Acme")
    inputlayer.finish(101, status=status)

    said = await new_process().resume_if_answered(101)

    assert message in said
    assert not model.requests
