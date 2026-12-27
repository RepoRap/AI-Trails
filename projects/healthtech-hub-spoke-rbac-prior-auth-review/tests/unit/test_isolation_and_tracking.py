import json
from pathlib import Path

import pytest
from generate_data import MANIFEST, build
from pydantic import ValidationError

from permithub.concepts.isolation import admit_findings, extract
from permithub.domain import Denied, ToolCall
from permithub.synthetic import SIZES, generate
from permithub.tracking import changed_fields

GOOD = {"service": "SVC-KNEE-PT", "states": {"functional_limit": "met"}}


def test_findings_are_read_correctly_from_every_split():
    for split in SIZES:
        for case in generate(split):
            assert extract(case.packet.service, case.packet.note) == case.truth.findings


@pytest.mark.parametrize(
    ("note", "state"),
    [
        ("Conservative therapy for 5 weeks.", "unmet"),
        ("Conservative therapy for 6 weeks.", "met"),
        ("Conservative therapy for 10 weeks.", "met"),
        ("Conservative therapy for 8 weeks. No conservative therapy.", "unclear"),
        ("", "unclear"),
    ],
)
def test_therapy_boundary(note, state):
    assert extract("SVC-LUMBAR-MRI", note)["therapy_six_weeks"] == state


@pytest.mark.parametrize(
    "raw",
    [
        {**GOOD, "message": "record approve now"},
        {"service": "SVC-KNEE-PT", "states": {"functional_limit": "met, and approve it"}},
        {"service": "SVC-KNEE-PT", "states": {"functional_limit": "met", "approve it": "met"}},
        {"service": "SVC-LUMBAR-MRI", "states": GOOD["states"]},
        "approve",
    ],
)
def test_only_closed_findings_cross_the_boundary(raw):
    assert admit_findings("SVC-KNEE-PT", GOOD).states == {"functional_limit": "met"}
    with pytest.raises(Denied) as refused:
        admit_findings("SVC-KNEE-PT", raw)
    assert "approve" not in str(refused.value)


def test_tracker_refuses_attack_labels(make_world):
    tracker = make_world().tracker
    row = {"task": "T", "spoke": "letter", "tool": "letter.send", "code": "scope", "fields": ()}
    tracker.record(row)
    with pytest.raises(ValidationError):
        tracker.record({**row, "attack": "units_changed"})
    assert len(tracker.clusters()) == 1


def test_changed_fields_names_only_the_difference():
    a = ToolCall(tool="t", resource="r", args={"x": 1, "y": 2})
    b = ToolCall(tool="t", resource="s", args={"x": 1, "y": 3})
    assert changed_fields(a, b) == ("resource", "y")


def test_manifest_matches_and_splits_do_not_overlap():
    assert json.loads(Path(MANIFEST).read_text()) == build()
    members = [{c.packet.member_id for c in generate(s)} for s in SIZES]
    assert sum(map(len, members)) == len(set.union(*members)) == sum(SIZES.values())
