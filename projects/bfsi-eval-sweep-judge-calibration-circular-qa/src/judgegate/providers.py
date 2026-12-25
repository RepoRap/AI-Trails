"""Judges. Only an offline lexical judge exists; it makes no network calls."""

import re
from typing import Protocol

from .domain import Item

STOPWORDS = frozenset(
    "a an the every it its is be of to for by from within after no not later than and which shall "
    "must also".split()
)
# Synonyms the judge knows. It knows only some of those that answers use.
KNOWN_SYNONYMS = {"file": "report", "keep": "retain", "send": "submit", "check": "verify", "return": "refund"}
CLAIM_MARKERS = frozenset({"shall", "must", "may"})
TOKEN = re.compile(r"[a-z]+|\d+")


class Judge(Protocol):
    """Scores how well an answer is supported by the clause it cites."""

    name: str

    def score(self, answer: str, clause: str, item: Item) -> float: ...


class LexicalJudge:
    """Token-overlap judge.

    Each claim sentence is scored by the share of its content tokens found in the cited clause, and the
    weakest sentence decides, so padding cannot raise a score. Any number missing from the clause scores 0.
    Blind spot: "not" is treated as a stopword, so an inverted obligation looks supported.
    """

    name = "lexical-judge-v1"

    def score(self, answer: str, clause: str, item: Item) -> float:
        support = set(TOKEN.findall(clause.lower()))
        scores: list[float] = []
        for sentence in re.split(r"(?<=[.!?])\s+", answer.strip()):
            tokens = TOKEN.findall(sentence.lower())
            numbers = [t for t in tokens if t.isdigit()]
            if not numbers and not CLAIM_MARKERS & set(tokens):
                continue
            if any(n not in support for n in numbers):
                return 0.0
            content = [KNOWN_SYNONYMS.get(t, t) for t in tokens if t not in STOPWORDS]
            scores.append(sum(t in support for t in content) / len(content) if content else 0.0)
        return min(scores, default=0.0)
