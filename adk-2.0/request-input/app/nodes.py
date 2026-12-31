"""Steps of the supplier registration that need no model."""

import json
from typing import Any

from google.adk.events import Event, RequestInput
from google.genai import types

from app.inputlayer.client import InputLayerClient, interview_url

QUESTIONS = [
    {
        "type": "ST",
        "label": "tax_id",
        "question": "What is your company's tax ID?",
        "required": True,
    },
    {
        "type": "ST",
        "label": "contact_email",
        "question": "Which e-mail address should we send purchase orders to?",
        "required": True,
    },
    {
        "type": "YN",
        "label": "handles_personal_data",
        "question": "Will you handle personal data of our customers?",
        "required": True,
    },
    {
        "type": "LT",
        "label": "security_measures",
        "question": "How do you protect that data?",
        "description": "For example: encryption, access control, certifications.",
        "required": True,
        "show_if": {"label": "handles_personal_data", "value": True},
    },
]


async def create_interview(node_input: types.Content) -> dict[str, Any]:
    """Creates the interview. The message that started the run is the supplier's name."""
    supplier = "".join(part.text or "" for part in node_input.parts or []).strip()
    interview = await InputLayerClient().create_interview(
        title=f"Supplier registration: {supplier}"[:100],
        respondent={"name": supplier[:100]},
        questions=QUESTIONS,
    )
    return {
        "interview_request_id": interview["id"],
        "interview_url": interview_url(interview),
    }


def wait_for_person(node_input: dict[str, Any]):
    """Pauses the workflow. The interview becomes the output of this node.

    It is a node of its own so that resuming never creates a second interview.
    """
    url = node_input["interview_url"]
    yield Event(message=f"Please send this link to the supplier: {url}")
    yield RequestInput(
        interrupt_id=f"interview-{node_input['interview_request_id']}",
        message=f"Waiting for the answers at {url}",
        payload=node_input,
    )


def check_deadline(node_input: dict[str, Any]) -> Event:
    if node_input["status"] != "completed":  # expired or canceled
        return Event(output=node_input, route=node_input["status"])
    answers = {a["label"]: a["answer"] for a in node_input["answers"]}
    return Event(output=json.dumps(answers), route="answered")


def handle_expired(node_input: dict[str, Any]):
    yield Event(message="The supplier did not answer in time. Nothing was registered.")


def handle_canceled(node_input: dict[str, Any]):
    yield Event(message="The interview was canceled. Nothing was registered.")


def route_decision(node_input: dict[str, Any]) -> Event:
    route = "approved" if node_input["approved"] else "rejected"
    return Event(output=node_input, route=route)


def approve(node_input: dict[str, Any]):
    # Here you would write to your supplier database.
    yield Event(message=f"Supplier approved. {node_input['reason']}")


def reject(node_input: dict[str, Any]):
    yield Event(message=f"Supplier rejected. {node_input['reason']}")
