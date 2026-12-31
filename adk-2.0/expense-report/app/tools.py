"""Tools of the expense agent."""

import asyncio
import html
from datetime import datetime
from typing import Any, Literal

from google.adk.tools import ToolContext
from google.genai import types
from pydantic import BaseModel, Field

from app import receipts, rules
from app.html_report import render
from app.inputlayer import InputLayerClient, InterviewRefused

MAX_INTERVIEWS = 2
REPORT_FILE = "report.html"


class Problem(BaseModel):
    expense_id: str
    kind: Literal["amount", "description", "receipt", "explanation"] = Field(
        description="What the employee has to correct or send. explanation: only a "
        "reason is missing."
    )
    message: str = Field(
        description="For the employee, in plain words: what does not match and what "
        "you need, without suggesting the answer. One or two sentences, with dates "
        "such as March 10."
    )


class ExpenseDecision(BaseModel):
    expense_id: str
    decision: rules.Decision
    reason: str = Field(description="One short sentence.")


async def read_receipts(expense_ids: list[str], tool_context: ToolContext) -> dict:
    """Reads the current receipt of each expense: the new one, if the employee sent it.

    Args:
        expense_ids: Ids of the expenses.
    """
    state = tool_context.state
    expenses = {e["id"]: e for e in state["report"]["expenses"]}
    if unknown := [i for i in expense_ids if i not in expenses]:
        return {"error": f"Unknown expenses: {unknown}"}

    async def read(expense_id: str) -> dict[str, Any]:
        name = state.get("files", {}).get(expense_id, expense_id)
        try:
            content = await _load(name, tool_context)
            if content is None:
                content = await receipts.download(expenses[expense_id]["receipt_url"])
                await tool_context.save_artifact(name, receipts.as_part(content))
            return (await receipts.read(content)).model_dump()
        except receipts.UnsupportedFile as error:
            nothing = receipts.Reading(
                is_receipt=False, seller="", date="", total=0, details=str(error)
            )
            return nothing.model_dump()

    readings = await asyncio.gather(*(read(i) for i in expense_ids))
    found = dict(zip(expense_ids, readings, strict=True))
    state["readings"] = state.get("readings", {}) | found
    return found


async def request_interview(
    problems: list[Problem], tool_context: ToolContext
) -> dict[str, Any]:
    """Asks the employee about every problem you found, in a single interview.

    It pauses you until the employee answers, which can take days. You are then resumed
    with the answers. If `status` is `expired`, the employee did not finish in time.
    If it is `canceled`, the interview was called off.

    Args:
        problems: Everything that needs the employee. An expense can have several.
    """
    state = tool_context.state
    problems = [Problem.model_validate(problem) for problem in problems]
    expenses = {e["id"]: e for e in state["report"]["expenses"]}
    if not problems or any(p.expense_id not in expenses for p in problems):
        return {"error": f"Send problems of these expenses: {list(expenses)}"}
    if state.get("waiting"):
        return {"error": "You already asked. End your turn and wait for the answers."}
    if state.get("interviews", 0) >= MAX_INTERVIEWS:
        return {"error": "The employee was asked enough. Finish the report."}

    blocks = []
    for expense_id in dict.fromkeys(problem.expense_id for problem in problems):
        expense = rules.current(expenses[expense_id], state)
        mine = [p for p in problems if p.expense_id == expense_id]
        questions = [
            q for i, p in enumerate(mine) for q in _questions(expense, p, i == 0)
        ]
        blocks.append(
            {"name": expenses[expense_id]["description"], "questions": questions}
        )

    report = state["report"]
    try:
        created = await InputLayerClient().create_interview(
            title=f"{report['title']}: expenses to review",
            respondent={"name": report["employee"]},
            blocks=blocks,
            # Comes back with the answers and says which paused call to resume.
            client_reference=f"{tool_context.session.id}/{tool_context.function_call_id}",
        )
    except InterviewRefused as error:
        return error.payload

    asked = {k: dict(v) for k, v in state.get("asked", {}).items()}
    answers = {k: dict(v) for k, v in state.get("answers", {}).items()}
    refused = {k: list(v) for k, v in state.get("refused", {}).items()}
    for problem in problems:
        # A second question about the same thing waits for a new answer.
        old = answers.get(problem.expense_id, {}).pop(problem.kind, None)
        if old is not None:
            before = asked[problem.expense_id][problem.kind]
            refused.setdefault(problem.expense_id, []).append([before, str(old)])
        asked.setdefault(problem.expense_id, {})[problem.kind] = problem.message
    state["refused"] = refused
    state["asked"] = asked
    state["answers"] = answers
    state["interviews"] = state.get("interviews", 0) + 1
    state["interview_id"] = created["id"]
    state["interview_url"] = created["interview_url"]
    state["waiting"] = True
    count = len(blocks)
    remember(
        state,
        f"The agent asked about {count} expense{'s' * (count != 1)} in one InputLayer interview, and stopped.",
    )
    return {"status": "pending", "interview_request_id": created["id"]}


async def finish_report(
    decisions: list[ExpenseDecision], tool_context: ToolContext
) -> dict[str, Any]:
    """Decides every expense and writes the final report.

    Args:
        decisions: One for each expense of the report.
    """
    state = tool_context.state
    if state.get("waiting"):
        return {"error": "Wait for the answers of the employee."}
    decisions = [ExpenseDecision.model_validate(decision) for decision in decisions]
    chosen = {d.expense_id: d for d in decisions}
    expenses = state["report"]["expenses"]
    if missing := [e["id"] for e in expenses if e["id"] not in chosen]:
        return {"error": f"Decide these expenses too: {missing}"}

    final = {}
    for expense in expenses:
        mine = chosen[expense["id"]]
        final[expense["id"]] = rules.decide(expense, state, mine.decision, mine.reason)
    state["decisions"] = {
        i: {"decision": d, "reason": r} for i, (d, r) in final.items()
    }
    remember(state, "The agent finished the report.")

    images = {}
    for expense_id, sent in state.get("files", {}).items():
        for name in (expense_id, sent):
            images[name] = await _load(name, tool_context)
    page = render(state.to_dict(), images).encode()
    await tool_context.save_artifact(
        REPORT_FILE, types.Part.from_bytes(data=page, mime_type="text/html")
    )
    return {"status": "finished", "decisions": state["decisions"]}


def _questions(expense: dict[str, Any], problem: Problem, first: bool) -> list[dict]:
    label = f"{expense['id']}_{problem.kind}"
    help_text = f"<p>{html.escape(problem.message)}</p>"
    if first:
        help_text += (
            f'<p><img src="{expense["receipt_url"]}" alt="Receipt" width="280"></p>'
        )
    question = {"label": label, "description": help_text, "required": True}
    if problem.kind == "amount":
        note = {
            "label": f"{label}_note",
            "type": "LT",
            "question": "Anything we should know about this amount?",
            "required": False,
        }
        ask = "What is the right amount?"
        amount = {"type": "CASH", "question": ask, "initial_value": expense["amount"]}
        return [question | amount, note]
    if problem.kind == "description":
        ask = "Please complete the description."
        text = {"type": "LT", "question": ask, "initial_value": expense["description"]}
        return [question | text]
    if problem.kind == "receipt":
        if sample := expense.get("sample_answer_url"):
            question["description"] += (
                f'<p>Trying the demo? Save and send <a href="{sample}">this receipt</a>.</p>'
            )
        return [
            question | {"type": "FILE", "question": "Please send the right receipt."}
        ]
    return [question | {"type": "LT", "question": "Please explain this expense."}]


async def _load(name: str, tool_context: ToolContext) -> bytes | None:
    part = await tool_context.load_artifact(name)
    return part.inline_data.data if part else None


def remember(state: Any, text: str) -> None:
    now = datetime.now().astimezone().isoformat(timespec="minutes")
    state["history"] = [*state.get("history", []), [now, text]]
