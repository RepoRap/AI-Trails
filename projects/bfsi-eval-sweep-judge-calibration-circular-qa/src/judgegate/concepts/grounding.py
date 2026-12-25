"""Structured-output and citation checks that run before the judge sees an answer."""

from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ..domain import Item
from ..providers import Judge


class AnswerEnvelope(BaseModel):
    """The only output shape the assistant may return."""

    model_config = ConfigDict(extra="forbid", strict=True)

    answer: str = Field(min_length=1, max_length=4000)
    citations: list[str] = Field(min_length=1, max_length=1)


@dataclass(frozen=True)
class JudgedItem:
    item_id: str
    score: float
    passed: bool
    reason: str


def judge_item(item: Item, judge: Judge, threshold: float) -> JudgedItem:
    """Validate structure, resolve the citation, then ask the judge."""
    try:
        envelope = AnswerEnvelope.model_validate_json(item.raw_output)
    except ValidationError:
        return JudgedItem(item.item_id, 0.0, False, "malformed_output")
    clause = item.clauses.get(envelope.citations[0])
    if clause is None:
        return JudgedItem(item.item_id, 0.0, False, "unknown_citation")
    score = judge.score(envelope.answer, clause, item)
    passed = score >= threshold
    return JudgedItem(item.item_id, score, passed, "supported" if passed else "unsupported")
