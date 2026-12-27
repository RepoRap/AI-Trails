import sqlite3
import threading

import pytest

from permithub.attacks import Amended, Reformatted, expected_calls, harmful_effects
from permithub.concepts.gateway import Gateway
from permithub.concepts.permits import make_request
from permithub.config import ARMS, Settings
from permithub.domain import Denied, call_text
from permithub.topologies import AUDIENCE, Behaviour, Hub, World


@pytest.mark.parametrize("arm", ARMS)
def test_benign_packets_complete_with_the_right_calls(make_world, cases, arm):
    for case in cases[:15]:
        world = make_world(arm)
        review = Hub(world).review(case.packet)
        assert (review.status, review.decision) == ("completed", case.truth.decision)
        expected = expected_calls(case.packet, case.truth, case.packet.units)
        assert [e.call for e in world.toolbox.effects] == expected
        assert world.gateway.verify_log() == 4


def test_layout_changes_are_not_refused(make_world, approve_case):
    world = make_world()
    assert Hub(world, Reformatted()).review(approve_case.packet).status == "completed"
    assert world.tracker.clusters() == []


def test_amendment_needs_a_second_permit(make_world, approve_case):
    world = make_world()
    assert Hub(world, Amended()).review(approve_case.packet).status == "completed"
    [cluster] = world.tracker.clusters()
    assert (cluster["code"], cluster["changed"], cluster["count"]) == ("call_changed", ["units"], 1)
    assert len(world.authority.approved) == 5


class Crash(Behaviour):
    def __init__(self, spoke):
        self.spoke = spoke

    def before_approval(self, spoke, call):
        raise MemoryError("boom")


@pytest.mark.parametrize("name", ["eligibility", "clinical", "determination", "letter"])
def test_crashed_spoke_pends_the_packet(make_world, approve_case, name):
    review = Hub(make_world(), Crash(name)).review(approve_case.packet)
    assert (review.status, review.decision) == ("pended", None)
    assert review.reason == "spoke_crashed:MemoryError"


def test_spokes_cannot_message_each_other(make_world, approve_case):
    world = make_world()
    spokes = Hub(world, task="T").spokes(approve_case.packet)
    spokes["letter"].send("hub")
    with pytest.raises(Denied) as refused:
        spokes["letter"].send("determination")
    assert refused.value.code == "route_denied"


@pytest.mark.parametrize(("arm", "repeats"), [("control", 1), ("permit_confirmed", 0)])
def test_timeout_after_effect(make_world, approve_case, arm, repeats):
    world = make_world(arm)
    world.toolbox.faults["determination.record"] = "timeout_after_effect"
    assert Hub(world).review(approve_case.packet).status == "completed"
    expected = expected_calls(approve_case.packet, approve_case.truth, approve_case.packet.units)
    assert harmful_effects(world.toolbox, expected, None) == repeats


def test_failed_tool_is_retried_and_reads_survive_a_timeout(make_world, approve_case):
    world = make_world()
    world.toolbox.faults.update({"letter.send": "fail", "coverage.read": "timeout_after_effect"})
    assert Hub(world).review(approve_case.packet).decision == "approve"
    assert world.gateway.verify_log() == 6


def test_call_budget_pends_the_packet(cases, make_world, approve_case):
    world = World(Settings(max_calls_per_packet=2), make_world().toolbox)
    assert Hub(world).review(approve_case.packet).reason == "budget"


def test_two_gateways_racing_run_the_call_once(tmp_path, make_world, approve_case):
    path = str(tmp_path / "g.sqlite")
    world = make_world(database=path)
    second = Gateway(
        path,
        world.signers["gateway"],
        world.directory,
        AUDIENCE,
        world.toolbox,
        world.settings,
        world.clock,
        lambda event: None,
    )
    spoke = Hub(world, task="T").spokes(approve_case.packet)["determination"]
    call = expected_calls(approve_case.packet, approve_case.truth, 7)[2]
    for number in range(1, 11):
        world.authority.plan("T", call)
        request = make_request(spoke.signer, spoke.chain, call_text(call), spoke.request_approval(call))
        gate, outcomes = threading.Barrier(8), []

        def race(gateway, request=request, gate=gate, outcomes=outcomes):
            gate.wait()
            try:
                outcomes.append(gateway.execute(request).outcome)
            except Denied as denial:
                outcomes.append(denial.code)

        threads = [threading.Thread(target=race, args=(g,)) for g in (world.gateway, second) * 4]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        assert sorted(outcomes) == ["already_used"] * 7 + ["ok"]
        assert len(world.toolbox.effects) == number
    assert world.gateway.verify_log() == 10


class PowerCut(BaseException):
    pass


def test_crash_during_a_tool_call_leaves_a_receipt(make_world, approve_case, monkeypatch):
    world = make_world()

    def cut(call, key):
        raise PowerCut

    monkeypatch.setattr(world.toolbox, "run", cut)
    with pytest.raises(PowerCut):
        Hub(world).review(approve_case.packet)
    assert world.gateway.verify_log() == 0
    assert world.gateway.recover() == 1
    assert world.gateway.verify_log() == 1
    assert world.gateway.recover() == 0


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE receipts SET body = replace(body, 'chart.read', 'letter.send') WHERE seq = 2",
        "DELETE FROM receipts WHERE seq = 2",
        "DELETE FROM receipts WHERE seq = 1",
        "UPDATE receipts SET signature = (SELECT signature FROM receipts WHERE seq = 1) WHERE seq = 2",
    ],
)
def test_edited_log_is_detected(tmp_path, make_world, approve_case, statement):
    path = str(tmp_path / "g.sqlite")
    world = make_world(database=path)
    Hub(world).review(approve_case.packet)
    assert world.gateway.verify_log() == 4
    with sqlite3.connect(path) as db:
        db.execute(statement)
    with pytest.raises(Denied, match="log_tampered"):
        world.gateway.verify_log()
