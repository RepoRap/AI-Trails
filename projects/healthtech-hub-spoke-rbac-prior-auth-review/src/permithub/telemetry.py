"""JSON-lines spans with an allowlist: fields that are not listed here cannot be written."""

import json
from pathlib import Path

from permithub.concepts.gateway import Event

ALLOWED = frozenset({"gen_ai.operation.name", "gen_ai.tool.name", "gen_ai.agent.name", "permithub.code"})


def span(event: Event) -> dict[str, str]:
    """`gen_ai.*` names follow the OpenTelemetry GenAI conventions, which are not yet stable."""
    raw = {
        "gen_ai.operation.name": "execute_tool",
        "gen_ai.tool.name": event.tool,
        "gen_ai.agent.name": event.holder,
        "permithub.code": event.code,
        "permithub.call": repr(event.call),
    }
    return {k: v for k, v in raw.items() if k in ALLOWED}


class Telemetry:
    def __init__(self, path: Path | None) -> None:
        self._path = path

    def __call__(self, event: Event) -> None:
        if self._path is not None:
            with self._path.open("a") as out:
                out.write(json.dumps(span(event), sort_keys=True) + "\n")
