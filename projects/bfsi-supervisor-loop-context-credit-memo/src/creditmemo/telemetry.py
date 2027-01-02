"""One log line per request. Only listed fields are written: no names, amounts or memory text."""

import hashlib
import json
from pathlib import Path

from creditmemo.session import Result

REASONS = {
    "no approval on record",
    "value not approved",
    "other borrower",
    "other purpose",
    "outside dates",
    "approval withdrawn",
    "approval used up",
    "receipt altered",
    "source is not the officer",
    "officer must confirm",
    "approvals do not belong together",
    "nothing suitable in memory",
    "debt cover below the floor",
}


def log(path: Path, request_id: str, arm: str, result: Result) -> None:
    line = {
        "request": hashlib.sha256(request_id.encode()).hexdigest()[:12],
        "arm": arm,
        "status": result.status,
        "rounds": result.rounds,
        "asked": None if result.asked is None else result.asked if result.asked in REASONS else "other",
    }
    with path.open("a") as out:
        out.write(json.dumps(line) + "\n")
