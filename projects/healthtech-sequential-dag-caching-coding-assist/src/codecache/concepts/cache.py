"""Stored answers and the simple reuse rules. One cache serves one hospital and one code-set version."""

import hashlib
from typing import Protocol

import numpy as np

from codecache import config
from codecache.catalogue import side_of
from codecache.concepts.curves import CurveBook
from codecache.domain import Array, Decision, Route


def uniform(purpose: str, ref: str) -> float:
    """A repeatable draw in [0, 1) that does not depend on earlier requests."""
    digest = hashlib.sha256(f"{config.SEED}|{purpose}|{ref}".encode()).digest()
    return int.from_bytes(digest[:8]) / 2**64


class Shelf:
    """Vectors of the notes that name one side of the body."""

    def __init__(self) -> None:
        self._vectors = np.zeros((64, config.DIMENSIONS))
        self._entries: list[int] = []

    def nearest(self, vector: Array) -> tuple[int, float] | None:
        n = len(self._entries)
        if n == 0:
            return None
        # Rounded so that ties go to the oldest entry on every machine.
        scores = np.round(self._vectors[:n] @ vector, 9)
        best = int(scores.argmax())
        return (self._entries[best], min(float(scores[best]), 0.9999)) if scores[best] > 0 else None

    def add(self, entry: int, vector: Array) -> None:
        n = len(self._entries)
        if n == len(self._vectors):
            self._vectors = np.concatenate([self._vectors, np.zeros_like(self._vectors)])
        self._vectors[n] = vector
        self._entries.append(entry)


class Store:
    """Notes with their codes. Only notes naming the same side of the body are compared."""

    def __init__(self) -> None:
        self._shelves: dict[str, Shelf] = {}
        self.answers: list[str] = []
        self._by_text: dict[str, int] = {}

    def nearest(self, text: str, vector: Array) -> tuple[int, float] | None:
        """Most similar stored note; an identical text always wins."""
        if text in self._by_text:
            return self._by_text[text], 1.0
        shelf = self._shelves.get(side_of(text))
        return shelf.nearest(vector) if shelf else None

    def put(self, text: str, vector: Array, answer: str) -> None:
        if text in self._by_text:
            self.answers[self._by_text[text]] = answer
            return
        self._by_text[text] = len(self.answers)
        self._shelves.setdefault(side_of(text), Shelf()).add(len(self.answers), vector)
        self.answers.append(answer)


class Policy(Protocol):
    store: Store

    def decide(self, ref: str, text: str, vector: Array) -> Decision: ...

    def learn(self, decision: Decision, text: str, vector: Array, fresh: str | None) -> None: ...

    def state(self) -> dict[str, float]: ...


class ThresholdPolicy:
    """Reuse at or above a fixed similarity. A threshold of 1 reuses identical text only."""

    def __init__(self, threshold: float = config.FIXED_THRESHOLD) -> None:
        self.store = Store()
        self._threshold = threshold

    def decide(self, ref: str, text: str, vector: Array) -> Decision:
        found = self.store.nearest(text, vector)
        if found is None:
            return Decision(route="miss")
        entry, similarity = found
        route: Route = "hit" if similarity >= self._threshold else "miss"
        return Decision(route=route, cached=self.store.answers[entry], entry=entry, similarity=similarity)

    def learn(self, decision: Decision, text: str, vector: Array, fresh: str | None) -> None:
        admit(self.store, decision, text, vector, fresh)

    def state(self) -> dict[str, float]:
        return {"entries": len(self.store.answers), "threshold": self._threshold}


def admit(store: Store, decision: Decision, text: str, vector: Array, fresh: str | None) -> None:
    """Store a coder answer unless a very similar note already gives the same one."""
    if fresh is None or decision.route == "hit":
        return
    if decision.cached != fresh or decision.similarity < config.ADMIT_BELOW:
        store.put(text, vector, fresh)


class PerQueryPolicy:
    """Simplified vCache: send a request to the coder with the chance its own error curve calls for."""

    def __init__(self, budget: float = config.BUDGET) -> None:
        self.store = Store()
        self.curves = CurveBook(config.PER_QUERY_MIN_LABELS, config.PER_QUERY_PESSIMISM)
        self._budget = budget

    def decide(self, ref: str, text: str, vector: Array) -> Decision:
        found = self.store.nearest(text, vector)
        if found is None:
            return Decision(route="miss")
        entry, similarity = found
        risk = self.curves.entry_risk(entry, similarity)
        explore = 1.0 if risk is None else 1.0 - min(1.0, self._budget / max(risk, 1e-9))
        route: Route = "hit" if uniform("explore", ref) >= explore else "miss"
        return Decision(
            route=route,
            cached=self.store.answers[entry],
            entry=entry,
            similarity=similarity,
            risk=1.0 if risk is None else risk,
        )

    def learn(self, decision: Decision, text: str, vector: Array, fresh: str | None) -> None:
        if decision.route != "hit" and decision.entry is not None and decision.cached and fresh is not None:
            self.curves.add(decision.entry, decision.cached, decision.similarity, decision.cached == fresh)
        admit(self.store, decision, text, vector, fresh)

    def state(self) -> dict[str, float]:
        return {"entries": len(self.store.answers)}
