"""Tools of the purchasing agent."""

from typing import Any, Literal

from pydantic import BaseModel, Field

from app.inputlayer.client import InputLayerClient, InterviewRefused, interview_url


class Question(BaseModel):
    label: str = Field(description="Unique snake_case name of the answer: tax_id.")
    question: str = Field(description="The question, as the person will read it.")
    type: Literal["ST", "LT", "NUM", "DATE", "YN", "MUL"] = Field(
        description="ST: short text. LT: long text. NUM: number. DATE: date. "
        "YN: yes or no. MUL: multiple choice."
    )
    options: list[str] = Field(
        default_factory=list,
        description="Only for MUL, where it is required: 2 or more. Else empty.",
    )


class Interview(BaseModel):
    title: str = Field(description="Short title of the interview.")
    respondent_name: str = Field(description="Person or company that will answer.")
    questions: list[Question] = Field(description="The questions, in order.")


# One Pydantic parameter: ADK 1.x cannot describe a list of models as a parameter.
async def request_interview(interview: Interview) -> dict[str, Any]:
    """Asks a person outside this conversation for information you do not have.

    Creates an interview and pauses you until the person answers, which can take days.
    You are then resumed with the answers. Ask everything you need in one interview.
    If `status` is `expired`, the person did not finish in time. If it is `canceled`,
    the interview was called off.

    Args:
        interview: Who will answer and what to ask.
    """
    interview = Interview.model_validate(interview)
    try:
        created = await InputLayerClient().create_interview(
            title=interview.title,
            respondent={"name": interview.respondent_name},
            questions=[
                question.model_dump(exclude_defaults=True) | {"required": True}
                for question in interview.questions
            ],
        )
    except InterviewRefused as error:
        return error.payload
    return {
        "status": "pending",
        "interview_request_id": created["id"],
        "interview_url": interview_url(created),
    }


def register_supplier(name: str, tax_id: str, contact_email: str) -> dict[str, str]:
    """Registers a supplier. Call it only with data the user or the supplier gave.

    Args:
        name: Name of the supplier.
        tax_id: Tax ID of the supplier.
        contact_email: E-mail address that receives the purchase orders.
    """
    # Here you would write to your supplier database.
    return {"status": "registered", "name": name}
