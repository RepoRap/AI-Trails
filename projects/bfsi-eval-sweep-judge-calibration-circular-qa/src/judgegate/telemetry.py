"""Redacted JSONL telemetry using GenAI-style attribute names."""

import json
import re
from pathlib import Path

PATTERNS = (
    re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b"),  # PAN-shaped
    re.compile(r"\b\d{4}[ -]?\d{4}[ -]?\d{4}(?:[ -]?\d{4})?\b"),  # Aadhaar- or card-shaped
    re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.]+\b"),
)


def redact(text: str) -> str:
    for pattern in PATTERNS:
        text = pattern.sub("[REDACTED]", text)
    return text


class Telemetry:
    """Appends one JSON object per event. Answer text is never accepted, only its length."""

    def __init__(self, path: Path | None) -> None:
        self.path = path
        self.events: list[dict[str, object]] = []

    def emit(self, name: str, **attributes: object) -> None:
        event = {"name": name, **attributes}
        clean = json.loads(redact(json.dumps(event, sort_keys=True, default=str)))
        self.events.append(clean)
        if self.path is not None:
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(clean, sort_keys=True) + "\n")
