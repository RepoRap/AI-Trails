"""Two outputs: allowlisted telemetry for dashboards, and a chained trace that can be replayed."""

import hashlib
import json
from collections.abc import Iterator
from pathlib import Path

from canarywatch.domain import Decision, Frozen

ALLOWED = frozenset({"claims.served_by", "claims.route", "claims.canary_state", "claims.drift_evidence"})
FIRST = "0" * 64


class TraceError(RuntimeError):
    """The trace is damaged, edited or incomplete."""


class Step(Frozen):
    """What a replay needs for one claim. A failed candidate call has no candidate score."""

    ref: str
    features: tuple[float, ...]
    incumbent_score: float
    candidate_score: float | None
    decision: Decision


def span(claim_number: str, claimant: str, decision: Decision) -> dict[str, object]:
    raw = {
        "claims.served_by": decision.served_by,
        "claims.route": decision.route,
        "claims.canary_state": decision.state,
        "claims.drift_evidence": round(decision.evidence, 4),
        "claims.number": claim_number,
        "claims.claimant": claimant,
    }
    return {k: v for k, v in raw.items() if k in ALLOWED}


class Recorder:
    """Appends to `trace.jsonl` and `telemetry.jsonl` in one directory."""

    def __init__(self, directory: Path, header: dict[str, object]) -> None:
        directory.mkdir(parents=True, exist_ok=True)
        self._trace = (directory / "trace.jsonl").open("w")
        self._telemetry = (directory / "telemetry.jsonl").open("w")
        self._last = FIRST
        self._count = 0
        self._append({"header": header})

    def _append(self, body: dict[str, object]) -> None:
        text = json.dumps(body, sort_keys=True)
        self._last = hashlib.sha256((self._last + text).encode()).hexdigest()
        self._trace.write(json.dumps({"body": text, "chain": self._last}) + "\n")

    def step(self, step: Step, telemetry: dict[str, object]) -> None:
        self._append({"step": step.model_dump()})
        self._telemetry.write(json.dumps(telemetry, sort_keys=True) + "\n")
        self._count += 1

    def close(self) -> str:
        """Seal the trace. The returned value should be kept elsewhere to detect a full rewrite."""
        self._append({"end": self._count})
        self._trace.close()
        self._telemetry.close()
        return self._last


def _bodies(path: Path) -> Iterator[dict[str, object]]:
    last = FIRST
    for number, line in enumerate(path.read_text().splitlines(), 1):
        entry = json.loads(line)
        expected = hashlib.sha256((last + entry["body"]).encode()).hexdigest()
        if entry["chain"] != expected:
            raise TraceError(f"line {number} does not match the chain")
        last = entry["chain"]
        yield json.loads(entry["body"])


def read_trace(path: Path) -> tuple[dict[str, object], list[Step]]:
    try:
        bodies = list(_bodies(path))
    except (json.JSONDecodeError, KeyError, TypeError) as error:
        raise TraceError("trace is not readable") from error
    if len(bodies) < 2 or "header" not in bodies[0] or bodies[-1].get("end") != len(bodies) - 2:
        raise TraceError("trace is incomplete")
    header = bodies[0]["header"]
    if not isinstance(header, dict):
        raise TraceError("trace header is not readable")
    return header, [Step.model_validate(b["step"]) for b in bodies[1:-1]]
