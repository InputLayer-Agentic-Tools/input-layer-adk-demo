"""The final report: what was reported, what was asked and what changed.

One file with the images inside, so that it can be sent or archived as it is.
"""

import base64
from datetime import date, datetime
from html import escape
from pathlib import Path
from typing import Any

from app import receipts, rules

CSS = Path(__file__).parent / "data" / "report.css"
TAGS = {
    "approved": ("ok", "Approved"),
    "manager": ("wait", "Manager decides"),
    "rejected": ("no", "Not paid"),
}


def render(state: dict[str, Any], images: dict[str, bytes | None]) -> str:
    """`images` has both receipts, by file name, of each expense that got a new one."""
    report = state["report"]
    items = [_item(expense, state, images) for expense in report["expenses"]]
    history = "".join(
        f"<li><time>{_moment(at)}</time><span>{escape(text)}</span></li>"
        for at, text in state.get("history", [])
    )
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(report["title"])}: expense report</title>
<style>
{CSS.read_text(encoding="utf-8")}</style>
</head>
<body>
<main>
<header class="top">
  <div>
    <h1>{escape(report["title"])}</h1>
    <p class="meta">Expense report by {escape(report["employee"])}, {escape(report["company"])}</p>
    <p class="meta">{escape(report["period"])}</p>
  </div>
  {_total(state)}
</header>
<div class="split num">{_split(state)}</div>
{"".join(items)}
<section class="log"><h2>How it was checked</h2><ol>{history}</ol></section>
<footer>Sample data. The company, the people and the receipts are fictitious.</footer>
</main>
</body>
</html>
"""


def _total(state: dict[str, Any]) -> str:
    expenses = state["report"]["expenses"]
    before = sum(e["amount"] for e in expenses)
    after = sum(
        rules.current(e, state)["amount"]
        for e in expenses
        if state["decisions"][e["id"]]["decision"] != "rejected"
    )
    difference = round(after - before, 2)
    if not difference:
        return f'<div class="total"><strong>{_money(after)}</strong></div>'
    word = "less" if difference < 0 else "more"
    return (
        f'<div class="total"><del>{_money(before)}</del><strong>{_money(after)}</strong>'
        f'<span class="meta">{_money(abs(difference))} {word} than reported</span></div>'
    )


def _split(state: dict[str, Any]) -> str:
    parts = []
    for decision, (css, name) in TAGS.items():
        amounts = [
            rules.current(e, state)["amount"]
            for e in state["report"]["expenses"]
            if state["decisions"][e["id"]]["decision"] == decision
        ]
        if amounts:
            count = f"{len(amounts)} expense{'s' * (len(amounts) != 1)}"
            parts.append(
                f'<span><span class="tag {css}">{name}</span> '
                f"{_money(sum(amounts))} in {count}</span>"
            )
    return "".join(parts)


def _item(expense: dict[str, Any], state: dict[str, Any], images: dict) -> str:
    now = rules.current(expense, state)
    decided = state["decisions"][expense["id"]]
    css, name = TAGS[decided["decision"]]
    day = date.fromisoformat(expense["date"])
    row = (
        f'<div class="row"><span class="meta">{day:%b} {day.day}</span>'
        f'<span class="name">{_change(expense["description"], now["description"])}</span>'
        f'<span class="num">{_change(_money(expense["amount"]), _money(now["amount"]))}</span>'
        f'<span><span class="tag {css}">{name}</span></span></div>'
    )
    detail = _talk(expense, state, decided) + _receipts(expense["id"], state, images)
    if detail:
        detail = f'<div class="detail">{detail}</div>'
    return f'<section class="item">{row}{detail}</section>\n'


def _talk(expense: dict[str, Any], state: dict[str, Any], decided: dict) -> str:
    asked = state.get("asked", {}).get(expense["id"], {})
    answers = state.get("answers", {}).get(expense["id"], {})
    name = state["report"]["employee"].split()[0]
    lines = []
    for message, answer in state.get("refused", {}).get(expense["id"], []):
        lines += [("Agent asked", message), (f"{name} said", f"“{answer}”")]
    for kind, message in asked.items():
        lines.append(("Agent asked", message))
        if kind not in answers:
            lines.append((name, "Did not answer."))
        elif kind == "receipt":
            lines.append((f"{name} sent", f"A new receipt: {answers[kind]}"))
        elif kind == "explanation":
            lines.append((f"{name} said", f"“{answers[kind]}”"))
        if note := answers.get(f"{kind}_note"):
            lines.append((f"{name} said", f"“{note}”"))
    if asked or decided["decision"] != "approved":
        lines.append(("Decision", decided["reason"]))
    if not lines:
        return ""
    rows = "".join(f"<dt>{escape(a)}</dt><dd>{escape(b)}</dd>" for a, b in lines)
    return f'<dl class="talk">{rows}</dl>'


def _receipts(expense_id: str, state: dict[str, Any], images: dict) -> str:
    sent = state.get("files", {}).get(expense_id)
    if not sent:
        return ""
    name = escape(state["report"]["employee"].split()[0])
    before = _figure("old", images[expense_id], "Before", "Attached to the report")
    after = _figure("new", images[sent], "After", f"Sent by {name} in the interview")
    return f'<div class="receipts">{before}{after}</div>'


def _figure(css: str, content: bytes | None, title: str, caption: str) -> str:
    return (
        f'<figure class="{css}"><div class="photo">{_picture(content, title)}</div>'
        f"<figcaption><b>{title}</b>{caption}</figcaption></figure>"
    )


def _picture(content: bytes | None, title: str) -> str:
    if content is None:
        return "No file"
    try:
        kind = receipts.mime_type(content)
    except receipts.UnsupportedFile:
        return "Unsupported file"
    if kind == "application/pdf":
        return "PDF file"
    data = base64.b64encode(content).decode()
    return f'<img src="data:{kind};base64,{data}" alt="Receipt, {title.lower()}">'


def _change(before: str, after: str) -> str:
    if before == after:
        return escape(after)
    return f"<del>{escape(before)}</del><ins>{escape(after)}</ins>"


def _money(value: float) -> str:
    return f"${value:,.2f}"


def _moment(at: str) -> str:
    moment = datetime.fromisoformat(at)
    return f"{moment:%b} {moment.day}, {moment.hour % 12 or 12}:{moment:%M %p %Z}"
