"""The JSON shapes the model must return."""

from typing import Literal

from pydantic import BaseModel, Field

Slot = Literal["09:00-11:00", "11:00-13:00", "13:00-15:00", "15:00-17:00"]
Intent = Literal[
    "give_details",   # answering our questions
    "confirm",
    "cancel",
    "reschedule",
    "unavailable",    # won't be home, but did not say cancel or reschedule
    "do_not_call",
    "question",       # only asking a question
    "talk_to_human",
    "unclear",
]


class ExtractedReply(BaseModel):
    """What one customer reply means. Content fields are always written in English."""

    language: Literal["english", "hindi", "hinglish"] = Field(
        description="Language the customer used. 'hinglish' is Hindi in Latin letters."
    )
    intent: Intent = Field(description="The customer's main intention.")
    appliance_problem: str | None = Field(
        description="The problem with the appliance, in short English. Null if not mentioned."
    )
    landmark: str | None = Field(
        description="A landmark near the customer's address, in English. Null if not mentioned."
    )
    preferred_slot: Slot | None = Field(
        description="The slot the customer clearly asked for. Null if absent, vague or unavailable."
    )
    time_mentioned: str | None = Field(
        description="The customer's own words about timing. Null if timing was not mentioned."
    )
    time_is_unclear: bool = Field(
        description="True when the customer mentioned timing but it cannot be mapped to exactly one slot."
    )
    is_urgent: bool = Field(
        description="True for a safety risk: burning smell, smoke, sparks, fire, electric shock, gas leak, flooding."
    )
    urgency_reason: str | None = Field(description="Short English reason if urgent, else null.")
    question: str | None = Field(
        description="Any question the customer asked about the service, translated to English. Null if none."
    )


class FaqAnswer(BaseModel):
    answerable: bool = Field(description="True only if the context directly answers the question.")
    source_id: str | None = Field(description="The id of the passage used. Null if not answerable.")
    answer: str | None = Field(description="A short answer for the customer. Null if not answerable.")
