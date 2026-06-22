"""Output contract for the support assistant.

Defined once as a Pydantic model and used to re-validate whatever the model
returns before any downstream system trusts it. The prompt (see
prompts/main_prompt.txt) states the same contract in prose and is the
primary format guidance the model follows; this is the safety net that
catches a payload that is syntactically valid JSON but semantically wrong
(e.g. confidence: 1.5, or a category outside the allowed set) before it is
returned.
"""

from __future__ import annotations

from typing import List, Literal

from pydantic import BaseModel, Field, ValidationError

Category = Literal["billing", "technical", "account", "general", "unsafe"]


class SupportResponse(BaseModel):
    answer: str
    confidence: float = Field(ge=0.0, le=1.0)
    actions: List[str]
    category: Category
    escalate: bool


def validate_response(raw: dict) -> SupportResponse:
    """Re-validate a dict against the contract. Raises ValidationError/ValueError on failure."""
    try:
        return SupportResponse.model_validate(raw)
    except ValidationError:
        raise
