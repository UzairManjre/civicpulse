"""Structured output contracts for every model call.

Every Ollama request is schema-constrained: the JSON Schema generated from
these Pydantic models is passed as the `format` parameter, so the sampler can
only emit conforming tokens. This is not optional hardening - a 7B model asked
for free-form JSON drifts within a handful of calls (missing fields, prose
wrapped around the object, invented keys), and the failure is silent.

Constraining the sampler also means the parse step cannot fail, so there is no
retry loop and no repair prompt to maintain.
"""

from pydantic import BaseModel, Field

from app.db.enums import Severity


class Classification(BaseModel):
    """Category + severity for a single report."""

    category: str = Field(description="One category key from the supplied list")
    severity: Severity = Field(description="low, medium, high or critical")
    reasoning: str = Field(
        description="One short sentence, plain language, explaining the severity call",
        max_length=300,
    )


class RootCause(BaseModel):
    """Hypothesis for what physically connects the reports in one issue.

    `confidence` is the model's own estimate and is displayed to staff, never
    used to auto-approve: routing only proceeds after a human verdict.
    `is_uncertain` exists so "I don't know" is a first-class answer rather than
    something the model has to express by inventing a low confidence number.
    """

    summary: str = Field(description="The likely shared physical cause, one line", max_length=200)
    explanation: str = Field(
        description="Two or three sentences a ward officer could read aloud", max_length=800
    )
    implicated_node_type: str | None = Field(
        default=None, description="Infrastructure type most likely at fault, or null"
    )
    confidence: float = Field(ge=0.0, le=1.0)
    is_uncertain: bool = Field(
        default=False, description="True when the evidence does not support any single cause"
    )


class PhotoCheck(BaseModel):
    """Does the photo actually show the claimed category?

    Deliberately biased toward accepting: a false reject silently drops a real
    civic complaint, which is far worse than letting a bad photo through.
    """

    matches_category: bool
    depicts: str = Field(description="What the image actually shows, a few words", max_length=120)
    reasoning: str = Field(max_length=300)


class WorkOrderDraft(BaseModel):
    """Structured instructions for a field crew, drafted from an issue."""

    title: str = Field(max_length=120)
    instructions: str = Field(description="Numbered, concrete field actions", max_length=1200)
    equipment: list[str] = Field(default_factory=list)
    estimated_hours: float = Field(ge=0.5, le=80.0)
