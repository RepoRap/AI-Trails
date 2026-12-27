"""Privilege separation: untrusted note text goes in, only a closed set of finding values comes out."""

import re

from pydantic import ValidationError

from permithub.domain import CRITERIA, Denied, FindingState, Frozen

# Sentence patterns for each finding: (says it is met, says it is not met).
PATTERNS: dict[str, tuple[str, str]] = {
    "therapy_six_weeks": (
        r"conservative therapy for (?:[6-9]|[1-9]\d) weeks",
        r"conservative therapy for [0-5] weeks|no conservative therapy",
    ),
    "neuro_deficit": (
        r"(?<!no )(?<!without )focal neurological deficit",
        r"(?:no|without) focal neurological",
    ),
    "functional_limit": (r"cannot climb stairs", r"climbs stairs without difficulty"),
    "daytime_sleepiness": (r"reports daytime sleepiness", r"denies daytime sleepiness"),
    "screening_positive": (r"screening questionnaire positive", r"screening questionnaire negative"),
}


class Findings(Frozen):
    service: str
    states: dict[str, FindingState]


def extract(service: str, note: str) -> dict[str, FindingState]:
    """Read findings from a note. Missing or contradictory evidence is `unclear`."""
    text = " ".join(note.lower().split())
    states: dict[str, FindingState] = {}
    for name in CRITERIA[service]:
        yes, no = (re.search(p, text) is not None for p in PATTERNS[name])
        states[name] = "unclear" if yes == no else "met" if yes else "unmet"
    return states


def admit_findings(service: str, raw: object) -> Findings:
    """The hub's side of the boundary. Anything but the expected keys and values is refused."""
    try:
        findings = Findings.model_validate(raw)
    except ValidationError:
        raise Denied("findings_rejected") from None  # the original error would quote note text
    if findings.service != service or set(findings.states) != set(CRITERIA[service]):
        raise Denied("findings_rejected")
    return findings
