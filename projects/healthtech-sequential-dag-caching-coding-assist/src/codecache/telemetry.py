"""One allowlisted line per request. Note text, codes and names never get here."""

import json
from pathlib import Path

from codecache.domain import JSON, Decision, Result

ALLOWED = frozenset(
    {
        "coding.request_ref",
        "coding.source",
        "coding.reason",
        "coding.cache_route",
        "coding.similarity",
        "coding.risk_bin",
        "coding.coder_calls",
    }
)


def span(ref: str, decision: Decision | None, coded: JSON | None, result: Result) -> JSON:
    raw: JSON = {"coding.request_ref": ref, "coding.source": result.source, "coding.reason": result.reason}
    if decision is not None and coded is not None:
        raw |= {
            "coding.cache_route": decision.route,
            "coding.similarity": round(decision.similarity, 3),
            "coding.risk_bin": decision.bin,
            "coding.coder_calls": coded["calls"],
            "coding.answer": coded["answer"],
        }
    return {k: v for k, v in raw.items() if k in ALLOWED}


class Telemetry:
    def __init__(self, path: Path) -> None:
        self._path = path

    def write(self, ref: str, decision: Decision | None, coded: JSON | None, result: Result) -> None:
        with self._path.open("a") as out:
            out.write(json.dumps(span(ref, decision, coded, result), sort_keys=True) + "\n")
