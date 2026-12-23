"""Starts the agent, and resumes it when the interview is over."""

import asyncio
import html
import json
import re
from pathlib import Path
from typing import Any

from google.adk.runners import Runner
from google.genai import types

from app import receipts
from app.inputlayer import InputLayerClient
from app.tools import output_dir, remember

DATA = Path(__file__).parent / "data"
USER_ID = "finance"
RUN_SECONDS = 14 * 60  # a claim lasts 15 minutes


class AlreadyClaimed(Exception):
    """Another process is resuming the agent right now."""


class ExpenseRunner:
    def __init__(self, runner: Runner, inputlayer: InputLayerClient):
        self.runner = runner
        self.inputlayer = inputlayer

    async def start(self, report: dict[str, Any]) -> dict[str, Any]:
        """Runs until the agent finishes or pauses. Returns the state of the session."""
        state = {"report": report}
        remember(state, f"The report arrived with {len(report['expenses'])} expenses.")
        session = await self.runner.session_service.create_session(
            app_name=self.runner.app_name, user_id=USER_ID, state=state
        )
        hidden = {"receipt_url", "sample_answer_url"}
        expenses = [
            {k: v for k, v in e.items() if k not in hidden} for e in report["expenses"]
        ]
        text = (
            f"{(DATA / 'policy.md').read_text()}\n\n# Expense report of "
            f"{report['employee']}: {report['title']}\n\n{json.dumps(expenses, indent=1)}"
        )
        message = types.Content(role="user", parts=[types.Part(text=text)])
        return await self._run(session.id, message)

    async def resume(self, interview_id: int) -> dict[str, Any] | None:
        """Resumes the agent. Returns None while the employee did not answer.

        Safe to call twice, in two machines: InputLayer lets only one process claim the
        interview, and takes the claim back if that process dies.
        """
        claim = await self.inputlayer.claim(interview_id)
        if not claim["claimed"]:
            if claim["reason"] == "not_ready":
                return None
            raise AlreadyClaimed(claim["reason"])

        code = claim["claim_code"]
        try:
            async with asyncio.timeout(RUN_SECONDS):
                state = await self._continue(interview_id, claim)
        except BaseException:
            await self.inputlayer.release(interview_id, code)
            raise
        await self.inputlayer.finish(interview_id, code)
        return state

    async def waiting(self) -> list[int]:
        """The interviews that a report of this database still waits for."""
        found = await self.runner.session_service.list_sessions(
            app_name=self.runner.app_name, user_id=USER_ID
        )
        return [
            s.state["interview_id"]
            for s in found.sessions
            if s.state.get("interview_id") and not s.state.get("report_path")
        ]

    async def _continue(self, interview_id: int, claim: dict) -> dict[str, Any]:
        session_id, call_id = claim["client_reference"].split("/", 1)
        state = await self._state(session_id)
        if _moved_on(state, interview_id):
            # Somebody did the work before and stopped just before saying so.
            return state

        changes = await _read_answers(state, claim, output_dir(session_id))
        # The files are already saved, and their links are not for the model to see.
        answers = [
            {k: a.get(k) for k in ("label", "text", "initial_value_changed")}
            for a in claim.get("answers", [])
        ]
        response = types.FunctionResponse(
            id=call_id,
            name="request_interview",
            response={"status": claim["status"], "answers": answers},
        )
        message = types.Content(
            role="user", parts=[types.Part(function_response=response)]
        )
        state = await self._run(session_id, message, changes)
        if not _moved_on(state, interview_id):
            raise RuntimeError("The agent stopped before finishing the report")
        return state

    async def _run(self, session_id, message, changes=None) -> dict[str, Any]:
        said = []
        async for event in self.runner.run_async(
            user_id=USER_ID,
            session_id=session_id,
            new_message=message,
            state_delta=changes,
        ):
            if event.partial or not event.content:
                continue
            said += [
                p.text for p in event.content.parts or [] if p.text and not p.thought
            ]
        return await self._state(session_id) | {"said": "\n".join(said)}

    async def _state(self, session_id: str) -> dict[str, Any]:
        session = await self.runner.session_service.get_session(
            app_name=self.runner.app_name, user_id=USER_ID, session_id=session_id
        )
        return dict(session.state)


def _moved_on(state: dict[str, Any], interview_id: int) -> bool:
    return bool(state.get("report_path")) or state["interview_id"] != interview_id


async def _read_answers(state: dict, claim: dict, folder: Path) -> dict[str, Any]:
    """What changes in the state: the answers, by expense and kind of problem."""
    answers = {k: dict(v) for k, v in state.get("answers", {}).items()}
    files = dict(state.get("files", {}))
    for answer in claim.get("answers", []):
        expense_id, kind = answer["label"].split("_", 1)
        if answer["answer"] in (None, "", []):
            continue
        value = answer["answer"]
        if kind == "amount":
            value = round(float(value), 2)
        elif kind == "receipt":
            files[expense_id] = await _save(
                value, folder / f"{expense_id}-{claim['id']}"
            )
            value = value["name"]
        else:
            value = _plain(value)
        answers.setdefault(expense_id, {})[kind] = value
    first_name = state["report"]["employee"].split()[0]
    event = (
        f"{first_name} did not finish in time."
        if claim["status"] == "expired"
        else f"{first_name} answered. The agent resumed and checked the answers."
    )
    changes = {"answers": answers, "files": files, "waiting": False}
    history = {"history": state["history"]}
    remember(history, event)
    return changes | history


async def _save(file: dict[str, str], path: Path) -> str:
    """The link of the file expires within an hour, so it is downloaded now."""
    path.write_bytes(await receipts.download(file["url"]))
    return str(path)


def _plain(text: str) -> str:
    """A long text comes as HTML from the editor of the interview."""
    without_tags = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", html.unescape(without_tags)).strip()
