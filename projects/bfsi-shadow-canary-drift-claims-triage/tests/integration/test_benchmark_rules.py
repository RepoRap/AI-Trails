"""The verdict rule from SPEC section 7, checked on hand-made results."""

import pytest
import run_benchmark as bench


def results(length=2100.0, ks=1900.0, found=1.0, delay=200.0, tuned_delay=300.0):
    clean = {"betting": {"claims_per_false_alarm": length}, "ks": {"claims_per_false_alarm": ks}}
    arms = {"betting": {"found": found, "mean_delay": delay}, "ks_tuned": {"mean_delay": tuned_delay}}
    return clean, {s: arms for s in bench.COVERED}


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        ({}, "APPLIED_IMPROVED"),
        ({"length": 1799.0}, "APPLIED_REGRESSED"),
        ({"length": 1801.0}, "APPLIED_TRADEOFF"),
        ({"found": 0.89}, "APPLIED_REGRESSED"),
        ({"delay": 301.0}, "APPLIED_TRADEOFF"),
    ],
)
def test_verdict_rule(change, expected):
    assert bench.verdict(*results(**change)) == expected


def test_run_length_counts_streams_that_never_alarm():
    out = bench.run_length([1000, None, 3000])
    assert out["claims_per_false_alarm"] == (1000 + bench.HORIZON + 3000) / 2


def test_delay_ignores_early_alarms_and_counts_misses():
    out = bench.detection([(400, []), (600, ["garage_distance"]), (None, [])], "ring")
    assert (out["streams_counted"], out["found"], out["mean_delay"]) == (2, 0.5, 800.0)


def test_tuning_reads_only_validation_claims(monkeypatch):
    seen = []
    real = bench.generate
    monkeypatch.setattr(bench, "generate", lambda split, *a: seen.append(split) or real(split, *a))
    bench.peak_curve(0)
    assert seen == ["validation"]
