"""The coder: a rule-based stand-in for an expensive language model."""

import hashlib
from collections.abc import Callable
from typing import Protocol

from codecache import config
from codecache.catalogue import CONTROL, VISIT, parse


class CoderError(RuntimeError):
    """The coder timed out or returned nothing usable."""


class Coder(Protocol):
    def code(self, text: str) -> str | None: ...


def _draw(label: str, text: str) -> float:
    return int.from_bytes(hashlib.sha256(f"{label}|{text}".encode()).digest()[:8]) / 2**64


class RuleCoder:
    """Parses the note. A fixed share of texts gets a plausible wrong answer, always the same one.

    With `updated` on, a fifth of the codes get a new form, as after an unannounced change of model.
    """

    def __init__(self, updated: bool = False) -> None:
        self.updated = updated
        self.calls = 0

    def code(self, text: str) -> str | None:
        self.calls += 1
        answer = parse(text)
        if answer is None:
            return None
        if _draw("mistake", text) < config.CODER_ERROR_RATE:
            options = sorted(CONTROL if answer[-1] in CONTROL else VISIT)
            answer = answer[:-1] + options[(options.index(answer[-1]) + 1) % len(options)]
        return renamed(answer) if self.updated else answer


def renamed(code: str) -> str:
    """The code after the silent update."""
    return code + "X" if _draw("update", code) < 0.2 else code


class FaultyCoder:
    """Fails on chosen calls."""

    def __init__(self, inner: Coder, fails: Callable[[int], bool]) -> None:
        self._inner, self._fails, self.calls = inner, fails, 0

    def code(self, text: str) -> str | None:
        self.calls += 1
        if self._fails(self.calls):
            raise CoderError("timeout")
        return self._inner.code(text)
