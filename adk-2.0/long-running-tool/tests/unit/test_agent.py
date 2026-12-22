import pytest
from fakes import FakeInputLayer, ScriptedModel
from google.adk.runners import Runner
from google.adk.sessions.database_session_service import DatabaseSessionService
from google.genai import types

from app import agent, tools
from app.inputlayer.bridge import InterviewBridge
from app.inputlayer.plugin import InterviewPlugin
from app.inputlayer.store import PendingStore

QUESTION = {"label": "tax_id", "question": "What is your tax ID?", "type": "ST"}


def call(tool: str, **args) -> types.Part:
    return types.Part(function_call=types.FunctionCall(name=tool, args=args))


def interview_call() -> types.Part:
    return call(
        "request_interview",
        interview={
            "title": "Acme",
            "respondent_name": "Acme",
            "questions": [QUESTION],
        },
    )


def register_call() -> types.Part:
    return call("register_supplier", name="Acme", tax_id="123", contact_email="a@b.co")


# The model sees the pending result and says a last thing before the wait.
PAUSE_REPLIES = [interview_call(), "I asked Acme."]


def last_tool_result(request) -> dict:
    return request.contents[-1].parts[0].function_response.response


@pytest.fixture
def inputlayer(monkeypatch):
    fake = FakeInputLayer()
    monkeypatch.setattr(tools, "InputLayerClient", fake.client)
    return fake


@pytest.fixture
def new_process(tmp_path, inputlayer):
    """Builds everything from the database file, as a new process would."""

    async def build() -> InterviewBridge:
        url = f"sqlite+aiosqlite:///{tmp_path}/test.db"
        store = PendingStore(url)
        app = agent.app.model_copy(update={"plugins": [InterviewPlugin(store)]})
        sessions = DatabaseSessionService(db_url=url)
        if not await sessions.get_session(app_name="app", user_id="u", session_id="s"):
            await sessions.create_session(app_name="app", user_id="u", session_id="s")
        runner = Runner(app=app, session_service=sessions)
        return InterviewBridge(runner, store, inputlayer.client())

    return build


def script(monkeypatch, *replies) -> ScriptedModel:
    model = ScriptedModel(replies=list(replies))
    monkeypatch.setattr(agent.root_agent, "model", model)
    return model


async def test_waits_for_the_person_and_registers(monkeypatch, inputlayer, new_process):
    model = script(monkeypatch, *PAUSE_REPLIES, register_call(), "Acme is registered.")

    await (await new_process()).start("u", "s", "Register Acme")

    assert inputlayer.created == [
        {
            "title": "Acme",
            "respondent": {"name": "Acme"},
            "questions": [{**QUESTION, "required": True}],
        }
    ]
    assert len(model.replies) == 2
    assert await (await new_process()).store.waiting() == [101]

    inputlayer.finish(101, tax_id="123")
    said = await (await new_process()).resume_if_answered(101)

    assert said == "Acme is registered."
    assert last_tool_result(model.requests[-2]) == inputlayer.interviews[101]
    assert len(inputlayer.created) == 1


async def test_does_not_pause_when_nothing_is_missing(
    monkeypatch, inputlayer, new_process
):
    script(monkeypatch, register_call(), "Acme is registered.")

    bridge = await new_process()
    said = await bridge.start("u", "s", "Register Acme, tax ID 123, a@b.co")

    assert said == "Acme is registered."
    assert inputlayer.created == []
    assert await bridge.store.waiting() == []


async def test_model_fixes_a_refused_interview(monkeypatch, inputlayer, new_process):
    problem = {"path": "questions[0].label", "fix": "Use snake_case"}
    inputlayer.refusals.append({"error": "invalid_request", "problems": [problem]})
    model = script(monkeypatch, interview_call(), *PAUSE_REPLIES)

    bridge = await new_process()
    await bridge.start("u", "s", "Register Acme")

    assert last_tool_result(model.requests[1])["problems"] == [problem]
    assert await bridge.store.waiting() == [101]
    assert model.replies == []


async def test_a_run_started_elsewhere_is_resumed_too(
    monkeypatch, inputlayer, new_process
):
    """As in the ADK web UI or a Pub/Sub trigger, which do not use our bridge."""
    script(monkeypatch, *PAUSE_REPLIES, "Welcome back.")
    message = types.Content(role="user", parts=[types.Part(text="Register Acme")])
    runner = (await new_process()).runner
    async for _ in runner.run_async(user_id="u", session_id="s", new_message=message):
        pass

    inputlayer.finish(101)

    assert await (await new_process()).resume_if_answered(101) == "Welcome back."
