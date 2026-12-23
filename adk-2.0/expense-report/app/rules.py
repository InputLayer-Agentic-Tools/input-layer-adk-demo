"""What the agent cannot decide by itself, whatever it reads or is told.

The model judges texts: is this description good enough? Money follows these rules, so
that no convincing answer can release a payment.
"""

from typing import Any, Literal

Decision = Literal["approved", "rejected", "manager"]

MANAGER_ABOVE = {"meal": 150.00}


def current(expense: dict[str, Any], state: dict[str, Any]) -> dict[str, Any]:
    """The expense with the corrections of the employee."""
    fixes = state.get("answers", {}).get(expense["id"], {})
    return expense | {k: fixes[k] for k in ("amount", "description") if k in fixes}


def unanswered(expense_id: str, state: dict[str, Any]) -> bool:
    asked = state.get("asked", {}).get(expense_id, {})
    return bool(set(asked) - set(state.get("answers", {}).get(expense_id, {})))


def decide(
    expense: dict[str, Any], state: dict[str, Any], decision: Decision, reason: str
) -> tuple[Decision, str]:
    """Returns the decision of the agent, or a stricter one."""
    if decision != "approved":
        return decision, reason
    if unanswered(expense["id"], state):
        return "rejected", "The employee did not answer in time."

    now = current(expense, state)
    receipt = state.get("readings", {}).get(expense["id"])
    if not receipt or not receipt["is_receipt"]:
        return "rejected", "There is no readable receipt."
    if abs(receipt["total"] - now["amount"]) >= 0.005:
        return "rejected", f"The receipt says ${receipt['total']:,.2f}."
    if receipt["date"] != now["date"]:
        return (
            "rejected",
            f"The receipt is from {receipt['date'] or 'an unknown date'}.",
        )
    limit = MANAGER_ABOVE.get(expense["category"])
    if limit and now["amount"] > limit:
        return "manager", f"{reason} Above ${limit:,.0f}, a manager decides."
    return decision, reason
