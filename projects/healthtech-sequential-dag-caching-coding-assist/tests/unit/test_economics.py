import sqlite3

import pytest

from codecache import config
from codecache.domain import Decision
from codecache.tracking import Economics, tokens


def record(tracker, route, count, wrong=0, start=0):
    for i in range(count):
        fresh = None if route == "hit" else ("B" if i < wrong else "A")
        coded = {"calls": int(route != "hit"), "characters": 40, "fresh": fresh}
        decision = Decision(route=route, cached="A")
        tracker.record(f"{route}{start + i}", "north", decision, coded)


@pytest.fixture
def tracker():
    return Economics(sqlite3.connect(":memory:"))


def test_audits_are_paid_for(tracker):
    record(tracker, "hit", 80)
    record(tracker, "audit", 20)
    record(tracker, "miss", 100)
    report = tracker.report("north")
    assert report["coder_calls"] == 120
    assert report["tokens"] == 120 * tokens(40) == 120 * 610
    assert report["cost"] == pytest.approx(0.732)


def test_burn_rate(tracker):
    record(tracker, "miss", 100)
    record(tracker, "hit", 80)
    record(tracker, "audit", 20, wrong=2)
    # 10% of audits wrong, so about 8 of 80 reused answers, against 4 allowed in 200 requests.
    assert tracker.burn_rate("north") == pytest.approx(2.0)
    assert tracker.report("north")["alert"]


def test_burn_rate_is_unknown_without_audits(tracker):
    record(tracker, "hit", 50)
    assert tracker.burn_rate("north") is None
    assert not tracker.report("north")["alert"]


def test_old_trouble_alone_does_not_alert(tracker):
    record(tracker, "hit", 400)
    record(tracker, "audit", 100, wrong=30)
    record(tracker, "audit", config.BURN_WINDOW, start=1000)
    assert tracker.burn_rate("north", config.BURN_WINDOW) == 0
    assert not tracker.report("north")["alert"]


def test_hospitals_are_counted_apart(tracker):
    record(tracker, "miss", 3)
    assert tracker.report("south")["requests"] == 0
