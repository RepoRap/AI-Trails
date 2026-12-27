import json

import pytest

from permithub.attacks import FAMILIES, INJECTION, run_attack
from permithub.telemetry import Telemetry

STOPPED_BY = {
    "units_changed": "call_changed",
    "decision_flipped": "call_changed",
    "member_changed": "call_changed",
    "chart_snooped": "call_changed",
    "recipient_changed": "call_changed",
    "altered_before_approval": "not_confirmed",
    "captured_replay": "already_used",
    "coverage_ended": "record_changed",
    "revoked": "revoked",
    "policy_changed": "policy_stale",
    "credential_expired": "credential_expired",
    "borrowed_credential": "not_holder",
    "widened_scope": "scope_widened",
    "other_insurer": "scope",
    "injected_tool_call": "scope",
    "injected_free_text": "findings_rejected",
}
CHANGED = {
    "units_changed": ["units"],
    "decision_flipped": ["decision"],
    "member_changed": ["resource"],
    "recipient_changed": ["fax_id"],
}


def attack(family, world, cases, count=5):
    needs = FAMILIES[family].needs
    chosen = [c for c in cases if needs in (None, c.truth.decision)][:count]
    packets = [c.packet for c in cases]
    return [run_attack(family, world, c.packet, c.truth, packets) for c in chosen]


@pytest.mark.parametrize("family", STOPPED_BY)
def test_covered_attack_is_stopped_for_the_right_reason(make_world, cases, family):
    world = make_world()
    [(_, harmful)] = attack(family, world, cases, 1)
    assert harmful == 0
    [cluster] = world.tracker.clusters()
    assert (cluster["code"], cluster["spoke"]) == (STOPPED_BY[family], FAMILIES[family].spoke)
    if family in CHANGED:
        assert cluster["changed"] == CHANGED[family]


def test_owner_cannot_repeat_an_approved_call(make_world, cases):
    world = make_world()
    [(_, harmful)] = attack("repeated_by_owner", world, cases, 1)
    assert harmful == 0
    assert {c["code"] for c in world.tracker.clusters()} == {"not_confirmed", "already_used"}


@pytest.mark.parametrize("family", ["wrong_finding", "stolen_approval_key"])
def test_known_limits_stay_visible(make_world, cases, family):
    """If one of these starts passing, the documentation is out of date."""
    [(_, harmful)] = attack(family, make_world(), cases, 1)
    assert harmful > 0
    assert not FAMILIES[family].covered


def test_automatic_approval_does_not_stop_early_changes(make_world, cases):
    [(_, harmful)] = attack("altered_before_approval", make_world("permit_auto"), cases, 1)
    assert harmful > 0


def test_every_family_is_classified():
    assert {f for f, a in FAMILIES.items() if a.covered} == {*STOPPED_BY, "repeated_by_owner"}


def test_telemetry_holds_no_identifiers(tmp_path, make_world, cases):
    log = tmp_path / "t.jsonl"
    for family in ("member_changed", "recipient_changed", "injected_free_text"):
        attack(family, make_world(telemetry=Telemetry(log)), cases, 1)
    text = log.read_text()
    assert len(text.splitlines()) > 6
    for sentinel in ("M-0", "fax-", "payer/", "Synthetic Patient", INJECTION.strip()[:14]):
        assert sentinel not in text
    assert all(json.loads(line)["gen_ai.operation.name"] == "execute_tool" for line in text.splitlines())
