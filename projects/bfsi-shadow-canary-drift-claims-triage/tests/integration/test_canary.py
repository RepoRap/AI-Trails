import pytest

from canarywatch import config
from canarywatch.synthetic import generate


def test_canary_share_is_respected_and_stable(serve):
    controller, decisions, batch = serve(1000, enabled=True)
    assert not controller.rolled_back
    share = sum(d.served_by == "candidate" for d in decisions) / len(decisions)
    assert share == pytest.approx(config.CANARY_SHARE, abs=0.04)
    _, again, _ = serve(1000, enabled=False)
    both = [(a.served_by, b.served_by) for a, b in zip(decisions, again, strict=True) if b.state == "canary"]
    assert all(a == b for a, b in both)


@pytest.mark.parametrize("enabled", [True, False])
def test_shift_rolls_back_and_empties_the_canary(serve, enabled):
    controller, decisions, _ = serve(1500, "ring", 300, enabled)
    assert controller.rolled_back and controller.reason == "drift"
    states = [d.state for d in decisions]
    first = states.index("rolled_back")
    assert first > 300
    assert set(states[first:]) == {"rolled_back"}
    assert all(d.served_by == "incumbent" for d in decisions[first:])


def test_alarm_names_the_moved_column(baseline, calibration):
    from canarywatch.topologies import CanaryController, build_monitor

    named = []
    controller = CanaryController(
        baseline,
        baseline.candidate,
        lambda: build_monitor(True, calibration),
        on_alarm=lambda claim, suspects: named.append(suspects),
    )
    batch = generate("validation", 0, 1500, "ring", 300)
    for i in range(1500):
        controller.handle(batch.claim(i))
    assert len(named) == 1
    assert "garage_distance" in named[0]


def test_one_candidate_error_falls_back_to_the_incumbent(serve):
    controller, decisions, _ = serve(200, fault=lambda call: None if call in (20, 90) else 0.0)
    assert not controller.rolled_back
    assert decisions[20].served_by == decisions[90].served_by == "incumbent"
    assert any(d.served_by == "candidate" for d in decisions[91:])


def test_repeated_candidate_errors_roll_back(serve):
    controller, decisions, _ = serve(60, fault=lambda call: None if call >= 10 else 0.0)
    assert controller.reason == "candidate_errors"
    states = [d.state for d in decisions]
    calm = 10 + config.ERROR_LIMIT
    assert states == ["canary"] * calm + ["rolled_back"] * (60 - calm)


def test_non_finite_candidate_score_counts_as_an_error(serve):
    controller, decisions, _ = serve(40, fault=lambda call: float("nan"))
    assert controller.reason == "candidate_errors"
    assert all(d.served_by == "incumbent" for d in decisions)


def test_only_a_named_reviewer_resumes(serve):
    controller, _, _ = serve(60, fault=lambda call: None if call < 5 else 0.0)
    with pytest.raises(PermissionError):
        controller.resume("  ")
    assert controller.rolled_back
    old = controller.monitor
    controller.resume("A. Reviewer")
    assert not controller.rolled_back and controller.monitor is not old
    assert controller.monitor.evidence == 0.0
    batch = generate("validation", 5, 100)
    assert any(controller.handle(batch.claim(i)).served_by == "candidate" for i in range(100))


def test_shadow_scores_do_not_change_incumbent_decisions(serve, baseline):
    _, decisions, batch = serve(300)
    expected = baseline.incumbent.score(batch.features) >= config.REFER_THRESHOLD
    for decision, refer in zip(decisions, expected, strict=True):
        if decision.served_by == "incumbent":
            assert (decision.route == "investigate") == refer


def test_candidate_beats_incumbent_before_any_shift(baseline):
    """Otherwise there would be no reason to run the canary."""
    batch = generate("validation", 9, 20_000)
    fraud = batch.fraud == 1
    old = baseline.incumbent.score(batch.features) >= config.REFER_THRESHOLD
    new = baseline.candidate.score(batch.features) >= config.REFER_THRESHOLD
    assert new[fraud].mean() > old[fraud].mean()
