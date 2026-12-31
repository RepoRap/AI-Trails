"""The verdict rule from SPEC section 8, checked on hand-made results."""

import pytest
import run_benchmark as bench


def arm(saved, error=0.01, over=0):
    return {"saved": saved, "error": error, "streams_over_budget": over}


def scenarios(budget, tuned_error=0.01, tuned_saved=0.28):
    arms = {
        "exact": arm(0.2, 0.0),
        "fixed": arm(0.25),
        "fixed_tuned": arm(tuned_saved, tuned_error),
        "per_query": arm(0.1),
        "budget": budget,
        "budget_trust_identical": arm(0.9),
    }
    return {name: {"arms": arms, "streams": 24} for name in bench.COVERED}


@pytest.mark.parametrize(
    ("budget", "options", "expected"),
    [
        (arm(0.3), {}, "APPLIED_IMPROVED"),
        (arm(0.26), {}, "APPLIED_TRADEOFF"),
        (arm(0.26), {"tuned_error": 0.03}, "APPLIED_IMPROVED"),
        (arm(0.19), {}, "APPLIED_REGRESSED"),
        (arm(0.3, error=0.021), {}, "APPLIED_REGRESSED"),
        (arm(0.3, over=2), {}, "APPLIED_IMPROVED"),
        (arm(0.3, over=3), {}, "APPLIED_REGRESSED"),
    ],
)
def test_verdict_rule(budget, options, expected):
    assert bench.verdict(scenarios(budget, **options)) == expected


def test_tuning_reads_only_validation_notes(monkeypatch):
    seen = []
    monkeypatch.setattr(bench, "NOTES", 50)
    real = bench.generate
    monkeypatch.setattr(bench, "generate", lambda split, *a: seen.append(split) or real(split, *a))
    bench.tuning_errors(0)
    assert seen == ["validation"]


def test_tuning_takes_the_lowest_cut_off_in_budget():
    errors = [[0.095 - 0.01 * i for i in range(len(bench.GRID))]]
    assert bench.tune(errors) == bench.GRID[8]


def test_served_errors_are_measured_against_the_coder(monkeypatch):
    monkeypatch.setattr(bench, "NOTES", 300)
    monkeypatch.setattr(bench, "CHANGE_AT", 150)
    notes = bench.prepare("validation", 0, "steady")
    assert bench.serve(bench.make("exact", 0.9), notes)["error"] == 0
    loose = bench.serve(bench.ThresholdPolicy(0.3), notes)
    assert loose["error"] > 0.05
    assert loose["error"] == pytest.approx(loose["saved"] * loose["error_among_reused"])
