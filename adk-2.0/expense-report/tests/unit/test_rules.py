import pytest

from app import receipts, rules

LUNCH = {
    "id": "lunch",
    "date": "2026-03-11",
    "category": "meal",
    "description": "Lunch",
    "amount": 18.75,
}


def state(date="2026-03-11", total=18.75, is_receipt=True, **more) -> dict:
    reading = {"date": date, "total": total, "is_receipt": is_receipt}
    return {"readings": {"lunch": reading}, **more}


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        (state(), "approved"),
        (state(total=18.76), "rejected"),
        (state(date="2026-03-12"), "rejected"),
        (state(is_receipt=False), "rejected"),
        ({}, "rejected"),
        (state(asked={"lunch": {"amount": "?"}}), "rejected"),
        (state(total=150.0, answers={"lunch": {"amount": 150.0}}), "approved"),
        (state(total=150.01, answers={"lunch": {"amount": 150.01}}), "manager"),
    ],
)
def test_an_approval_needs_a_matching_receipt(given, expected):
    assert rules.decide(LUNCH, given, "approved", "Ok.")[0] == expected


def test_never_relaxes_the_decision_of_the_agent():
    assert rules.decide(LUNCH, state(), "rejected", "No.") == ("rejected", "No.")


@pytest.mark.parametrize("content", [b"<svg onload=alert(1)>", b"", b"GIF89a"])
def test_refuses_files_by_their_content(content):
    with pytest.raises(receipts.UnsupportedFile):
        receipts.mime_type(content)
