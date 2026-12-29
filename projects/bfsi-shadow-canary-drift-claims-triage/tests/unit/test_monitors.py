import math

import numpy as np
import pytest

from canarywatch import config
from canarywatch.concepts.monitors import BettingMonitor, KSMonitor, PSIMonitor, ks_limit


def warmed(calibration, rows):
    monitor = BettingMonitor(calibration, target_run_length=1e12)
    for row in rows:
        monitor.observe(row)
    return monitor


def test_bet_is_fixed_before_the_claim_is_seen(rng):
    """At a refit step the evidence must follow from the function learned before this claim."""
    monitor = warmed(rng.standard_normal((500, 12)), rng.standard_normal((79, 12)))
    witness, null_mean, evidence = monitor.witness, monitor.null_mean, monitor.evidence
    row = np.full(12, 6.0)
    monitor.observe(row)
    assert monitor.witness is not witness, "this claim should have triggered a refit"
    expected = (1 + evidence) * (1 + config.BET * (float(witness(row)) - null_mean))
    assert monitor.evidence == pytest.approx(expected, rel=1e-12)


def test_payoff_is_centred_on_calibration_claims(rng):
    """A stream equal to the calibration claims earns nothing on average under a fixed function."""
    calibration = rng.standard_normal((500, 12))
    monitor = warmed(calibration, rng.standard_normal((80, 12)))
    payoffs = monitor.witness(calibration) - monitor.null_mean
    assert abs(payoffs.mean()) < 1e-12


def test_evidence_accumulates_across_claims(rng):
    """With a zero payoff the detector must grow by exactly one per claim."""
    monitor = warmed(rng.standard_normal((500, 12)), rng.standard_normal((60, 12)))
    monitor.witness = lambda row: np.array(monitor.null_mean)
    for _ in range(9):
        monitor.observe(np.zeros(12))
    assert monitor.evidence == pytest.approx(9.0)


def test_no_bets_during_burn_in(rng):
    monitor = warmed(rng.standard_normal((500, 12)), rng.standard_normal((config.BURN_IN, 12)))
    assert monitor.evidence == 0.0
    assert monitor.witness is not None


def test_learned_function_does_not_depend_on_calibration(rng):
    rows = rng.standard_normal((200, 12))
    first = warmed(rng.standard_normal((500, 12)), rows)
    second = warmed(rng.standard_normal((500, 12)) + 1, rows)
    assert first.witness.columns == second.witness.columns
    assert np.array_equal(first.witness.beta, second.witness.beta)
    assert first.null_mean != second.null_mean


def test_history_keeps_the_latest_claims_in_order(rng):
    n = config.HISTORY + 37
    monitor = BettingMonitor(rng.standard_normal((50, 12)), 1e300)
    rows = np.repeat(np.arange(n, dtype=float)[:, None], 12, axis=1)
    for i, row in enumerate(rows):
        monitor._history[i % config.HISTORY] = row
    monitor._seen = n
    assert monitor._ordered_history()[:, 0].tolist() == list(range(37, n))


def test_alarm_latches(rng):
    monitor = BettingMonitor(rng.standard_normal((500, 12)), target_run_length=5)
    alarms = [
        monitor.observe(row) for row in rng.standard_normal((400, 12)) + np.linspace(0, 4, 400)[:, None]
    ]
    first = alarms.index(True)
    assert all(alarms[first:])
    frozen = monitor.evidence
    monitor.observe(np.zeros(12))
    assert monitor.evidence == frozen


def test_tiny_calibration_is_refused():
    with pytest.raises(ValueError, match="at least two"):
        BettingMonitor(np.zeros((1, 12)))


def test_ks_level_is_split_across_columns():
    """Reference values: scaled KS cut-offs are 1.358 at 5% and 1.628 at 1%."""
    assert ks_limit(0.05, 1) == pytest.approx(1.358, abs=1e-3)
    assert ks_limit(0.05, 5) == pytest.approx(1.628, abs=1e-3)
    assert ks_limit(0.05, 12) == pytest.approx(math.sqrt(-math.log(0.05 / 24) / 2))


def test_ks_distance_matches_a_direct_calculation(rng):
    reference, window = (
        rng.standard_normal((300, 1)),
        np.round(rng.standard_normal((config.WINDOW, 1)) + 0.3, 1),
    )
    monitor = KSMonitor(reference)
    monitor._window[:] = window
    grid = np.concatenate([reference, window])[:, 0]
    direct = max(abs((reference <= g).mean() - (window <= g).mean()) for g in grid)
    scale = math.sqrt(300 * config.WINDOW / (300 + config.WINDOW))
    assert monitor.distances()[0] == pytest.approx(direct * scale)


def test_psi_is_near_zero_for_same_data_and_large_for_shifted(rng):
    reference = rng.standard_normal((1000, 2))
    monitor = PSIMonitor(reference)
    monitor._window[:] = rng.standard_normal((config.WINDOW, 2)) + [0, 1]
    same, moved = monitor.distances()
    assert 0 <= same < 0.2 < moved


@pytest.mark.parametrize("kind", [KSMonitor, PSIMonitor])
def test_windowed_tests_wait_for_a_full_window(kind, rng):
    monitor = kind(rng.standard_normal((500, 12)))
    alarms = [monitor.observe(np.full(12, 9.0)) for _ in range(config.WINDOW)]
    assert alarms.index(True) == config.WINDOW - 1
