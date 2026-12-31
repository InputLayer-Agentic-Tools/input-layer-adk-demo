import asyncio
import json

import pytest
from fakes import FakeInputLayer, ScriptedModel
from google.adk.artifacts.file_artifact_service import FileArtifactService
from google.adk.runners import Runner
from google.adk.sessions.database_session_service import DatabaseSessionService
from google.genai import types

from app import agent, receipts, tools
from app.run import DATA, AlreadyClaimed, ExpenseRunner

REPORT = json.loads((DATA / "report.json").read_text())
IDS = [e["id"] for e in REPORT["expenses"]]
PNG = b"\x89PNG\r\n\x1a\n"
NEW_TAXI = "https://files.example/new-taxi.png"

# What each receipt says. The samples of the report have three problems.
RECEIPTS = {
    "01-flight.png": ("2026-03-10", 286.40),
    "02-taxi-wrong-ride.png": ("2026-02-24", 17.20),
    "03-hotel.png": ("2026-03-12", 408.00),
    "04-dinner.png": ("2026-03-11", 164.00),
    "05-lunch.png": ("2026-03-11", 18.75),
    "06-parking.png": ("2026-03-12", 24.00),
    "new-taxi.png": ("2026-03-10", 38.50),
}
PROBLEMS = [
    {"expense_id": "taxi", "kind": "receipt", "message": "This is another <ride>."},
    {"expense_id": "hotel", "kind": "amount", "message": "$480.00 or $408.00?"},
    {"expense_id": "dinner", "kind": "description", "message": "Who was there?"},
]
GOOD_ANSWERS = {
    "taxi_receipt": {"name": "taxi.png", "type": "image/png", "url": NEW_TAXI},
    "hotel_amount": 408.0,
    "hotel_amount_note": "<p>I swapped <b>two</b> digits.</p>",
    "dinner_description": "<p>Dinner with Priya &amp; Tom, delivery schedule</p>",
}


def call(tool: str, **args) -> types.Part:
    return types.Part(function_call=types.FunctionCall(name=tool, args=args))


def finish(**decisions) -> types.Part:
    chosen = dict.fromkeys(IDS, "approved") | decisions
    return call(
        "finish_report",
        decisions=[
            {"expense_id": i, "decision": d, "reason": "It is right."}
            for i, d in chosen.items()
        ],
    )


READ_ALL = call("read_receipts", expense_ids=IDS)
ASK = call("request_interview", problems=PROBLEMS)
PAUSE = [READ_ALL, ASK, "I asked Dana."]
RESUME = [call("read_receipts", expense_ids=["taxi"]), finish(), "Done."]


@pytest.fixture
def inputlayer(monkeypatch, tmp_path):
    fake = FakeInputLayer()
    monkeypatch.setenv("INPUTLAYER_API_KEY", "idx_test")
    monkeypatch.setattr(tools, "InputLayerClient", fake.client)

    async def download(url: str) -> bytes:
        return PNG + url.rsplit("/", 1)[-1].encode()

    async def read(content: bytes) -> receipts.Reading:
        date, total = RECEIPTS[content.removeprefix(PNG).decode()]
        return receipts.Reading(
            is_receipt=True, seller="S", date=date, total=total, details="D"
        )

    monkeypatch.setattr(receipts, "download", download)
    monkeypatch.setattr(receipts, "read", read)
    return fake


@pytest.fixture
def new_process(tmp_path, inputlayer):
    """Builds everything from the database file, as a new process would."""

    def build() -> ExpenseRunner:
        sessions = DatabaseSessionService(db_url=f"sqlite+aiosqlite:///{tmp_path}/t.db")
        files = FileArtifactService(tmp_path / "files")
        runner = Runner(app=agent.app, session_service=sessions, artifact_service=files)
        return ExpenseRunner(runner, inputlayer.client())

    return build


def script(monkeypatch, *replies) -> ScriptedModel:
    model = ScriptedModel(replies=list(replies))
    monkeypatch.setattr(agent.root_agent, "model", model)
    return model


def decisions(state: dict) -> dict:
    return {i: d["decision"] for i, d in state["decisions"].items()}


async def test_asks_everything_in_one_interview_with_named_blocks(
    monkeypatch, inputlayer, new_process
):
    model = script(monkeypatch, *PAUSE)

    state = await new_process().start(REPORT)

    assert model.replies == []
    assert state["interview_url"] == "https://form.example/101"
    [created] = inputlayer.created
    assert [b["name"] for b in created["blocks"]] == [
        "Taxi from the airport to the hotel",
        "Marlow Hotel, 2 nights",
        "Dinner",
    ]
    [taxi], [hotel, note], [dinner] = [b["questions"] for b in created["blocks"]]
    assert (taxi["type"], "initial_value" in taxi) == ("FILE", False)
    assert "another &lt;ride&gt;." in taxi["description"]
    assert (hotel["type"], hotel["initial_value"]) == ("CASH", 480.0)
    assert (note["label"], note["required"]) == ("hotel_amount_note", False)
    assert (dinner["type"], dinner["initial_value"]) == ("LT", "Dinner")


async def test_resumes_in_another_process_and_writes_the_report(
    monkeypatch, inputlayer, new_process
):
    model = script(monkeypatch, *PAUSE, *RESUME)
    await new_process().start(REPORT)
    assert await new_process().waiting() == [101]
    assert await new_process().interview_url("unknown") is None
    assert await new_process().resume(101) is None
    inputlayer.answer(**GOOD_ANSWERS)

    state = await new_process().resume(101)

    expected = dict.fromkeys(IDS, "approved") | {"dinner": "manager"}
    assert decisions(state) == expected
    assert await new_process().waiting() == []
    assert inputlayer.calls[-2:] == ["claim", "finish"]
    page = await new_process().report(state["session_id"])
    assert "<del>$480.00</del><ins>$408.00</ins>" in page
    assert "<del>$1,011.65</del><strong>$939.65</strong>" in page
    assert "<del>Dinner</del><ins>Dinner with Priya &amp; Tom" in page
    assert "“I swapped two digits.”" in page
    assert page.count('src="data:image/png;base64,') == 2
    # The model gets the texts, never the signed link of the file.
    assert NEW_TAXI not in str(model.requests[len(PAUSE)].contents)


async def test_the_same_notice_twice_resumes_once(monkeypatch, inputlayer, new_process):
    model = script(monkeypatch, *PAUSE, *RESUME)
    await new_process().start(REPORT)
    inputlayer.answer(**GOOD_ANSWERS)

    results = await asyncio.gather(
        *(new_process().resume(101) for _ in range(5)), return_exceptions=True
    )

    assert sum(isinstance(r, dict) for r in results) == 1
    assert sum(isinstance(r, AlreadyClaimed) for r in results) == 4
    assert model.replies == []
    with pytest.raises(AlreadyClaimed, match="finished"):
        await new_process().resume(101)


async def test_a_failure_gives_the_interview_back(monkeypatch, inputlayer, new_process):
    script(monkeypatch, *PAUSE, RuntimeError("model is down"))
    await new_process().start(REPORT)
    inputlayer.answer(**GOOD_ANSWERS)
    with pytest.raises(RuntimeError, match="model is down"):
        await new_process().resume(101)
    assert inputlayer.calls[-1] == "release"

    script(monkeypatch, *RESUME)
    state = await new_process().resume(101)

    assert decisions(state)["hotel"] == "approved"


async def test_a_process_that_died_before_finishing_does_not_repeat_the_work(
    monkeypatch, inputlayer, new_process
):
    script(monkeypatch, *PAUSE, *RESUME)
    await new_process().start(REPORT)
    inputlayer.answer(**GOOD_ANSWERS)
    dead = new_process()

    async def die(*args):
        raise ConnectionError

    dead.inputlayer.finish = die
    with pytest.raises(ConnectionError):
        await dead.resume(101)
    inputlayer.expire_claim(101)

    model = script(monkeypatch)
    state = await new_process().resume(101)

    assert state["decisions"]
    assert model.requests == []
    assert inputlayer.interviews[101]["finished"]


async def test_asks_again_only_about_the_bad_answer(
    monkeypatch, inputlayer, new_process
):
    again = call("request_interview", problems=[PROBLEMS[2]])
    script(monkeypatch, *PAUSE, again, "I asked again.", finish(), "Done.")
    await new_process().start(REPORT)
    inputlayer.answer(**GOOD_ANSWERS | {"dinner_description": "asdf"})

    state = await new_process().resume(101)

    assert await new_process().waiting() == [102]
    assert [b["name"] for b in inputlayer.created[1]["blocks"]] == ["Dinner"]
    assert "description" not in state["answers"]["dinner"]
    assert state["answers"]["hotel"]["amount"] == 408.0

    inputlayer.answer(dinner_description="Dinner with Priya, delivery schedule")
    state = await new_process().resume(102)
    assert decisions(state)["dinner"] == "manager"
    assert "“asdf”" in await new_process().report(state["session_id"])


@pytest.mark.parametrize(
    "status, event",
    [("expired", "did not finish in time."), ("canceled", "was canceled.")],
)
async def test_an_interview_without_answers_pays_nothing_that_was_asked(
    monkeypatch, inputlayer, new_process, status, event
):
    script(monkeypatch, *PAUSE, finish(), "Done.")
    await new_process().start(REPORT)
    inputlayer.answer(status=status)

    state = await new_process().resume(101)

    rejected = dict.fromkeys(("taxi", "hotel", "dinner"), "rejected")
    assert decisions(state) == dict.fromkeys(IDS, "approved") | rejected
    page = await new_process().report(state["session_id"])
    assert "Did not answer." in page
    assert event in page
    assert "<del>$1,011.65</del><strong>$329.15</strong>" in page


async def test_the_model_cannot_finish_nor_ask_twice_while_it_waits(
    monkeypatch, inputlayer, new_process
):
    model = script(monkeypatch, READ_ALL, ASK, finish(), ASK, "I will wait.")

    state = await new_process().start(REPORT)

    assert model.replies == []
    assert "decisions" not in state
    assert len(inputlayer.created) == 1
