import math

import numpy as np
import pytest

from judgegate.concepts.calibration import (
    Claim,
    Estimate,
    JudgeCalibration,
    cohen_kappa,
    corrected_estimate,
    decide,
    expected_calibration_error,
    labels_needed_per_class,
    naive_estimate,
    pick_threshold,
)

PAPER = JudgeCalibration(100, 97, 100, 35)


def test_matches_worked_example_in_paper():
    """INV-01: arXiv 2612.25066 reports 0.839 with interval 0.785 to 0.892, against a naive 0.861 to 0.879."""
    fixed = corrected_estimate(4350, 5000, PAPER, 0.95)
    assert (round(fixed.point, 3), round(fixed.lower, 3), round(fixed.upper, 3)) == (0.839, 0.785, 0.892)
    raw = naive_estimate(4350, 5000, 0.95)
    assert (round(raw.lower, 3), round(raw.upper, 3)) == (0.861, 0.879)
    assert decide(raw, 0.85) is Claim.SUPPORTED
    assert decide(fixed, 0.85) is Claim.INCONCLUSIVE


def test_correction_inverts_the_confusion_model():
    tpr, fpr, rate = 0.9, 0.2, 0.7
    observed = round(100_000 * (rate * tpr + (1 - rate) * fpr))
    estimate = corrected_estimate(observed, 100_000, JudgeCalibration(1000, 900, 1000, 200), 0.95)
    assert estimate.point == pytest.approx(rate, abs=1e-4)


def test_perfect_judge_reduces_to_naive():
    perfect = JudgeCalibration(200, 200, 200, 0)
    fixed, raw = corrected_estimate(900, 1000, perfect, 0.95), naive_estimate(900, 1000, 0.95)
    assert (fixed.point, fixed.lower, fixed.upper) == pytest.approx((raw.point, raw.lower, raw.upper))


def test_interval_covers_truth_when_error_rates_transfer():
    """INV-03, on draws from the model itself."""
    rng = np.random.default_rng(42)
    tpr, fpr, rate, m, n, trials = 0.88, 0.25, 0.85, 150, 2000, 1500
    covered = 0
    for _ in range(trials):
        cal = JudgeCalibration(m, int(rng.binomial(m, tpr)), m, int(rng.binomial(m, fpr)))
        e = corrected_estimate(int(rng.binomial(n, rate * tpr + (1 - rate) * fpr)), n, cal, 0.95)
        covered += e.lower <= rate <= e.upper
    assert covered / trials >= 0.92


@pytest.mark.parametrize(
    ("lower", "upper", "claim"),
    [
        (0.86, 0.95, Claim.SUPPORTED),
        (0.82, 0.92, Claim.INCONCLUSIVE),
        (0.80, 0.86, Claim.INCONCLUSIVE),
        (0.70, 0.84, Claim.REFUTED),
    ],
)
def test_decision_uses_the_whole_interval(lower, upper, claim):
    assert decide(Estimate((lower + upper) / 2, lower, upper, "x"), 0.85) is claim


def test_label_plan_reaches_the_requested_width():
    m = labels_needed_per_class(0.9, 0.2, 0.85, 5000, 0.05)
    observed = round(5000 * (0.85 * 0.9 + 0.15 * 0.2))
    e = corrected_estimate(observed, 5000, JudgeCalibration(m, round(m * 0.9), m, round(m * 0.2)), 0.95)
    assert (e.upper - e.lower) / 2 == pytest.approx(0.05, abs=0.002)
    with pytest.raises(ValueError, match="unreachable"):
        labels_needed_per_class(0.9, 0.2, 0.85, 200, 0.01)


def test_agreement_metrics_on_hand_computed_cases():
    assert cohen_kappa([True, True, False, False], [True, False, False, False]) == pytest.approx(0.5)
    assert expected_calibration_error([0.95, 0.95], [True, False]) == pytest.approx(0.45)
    assert pick_threshold([0.9, 0.8, 0.4, 0.3], [True, True, False, False]) == 0.8


def test_bad_counts_and_useless_judges_are_refused():
    with pytest.raises(ValueError, match="inconsistent"):
        JudgeCalibration(10, 11, 10, 0)
    with pytest.raises(ValueError, match="at least one"):
        JudgeCalibration(0, 0, 10, 0)
    with pytest.raises(ValueError, match="does not separate"):
        corrected_estimate(5, 10, JudgeCalibration(10, 5, 10, 5), 0.95)
    assert math.isfinite(corrected_estimate(0, 10, JudgeCalibration(10, 10, 10, 0), 0.95).lower)
