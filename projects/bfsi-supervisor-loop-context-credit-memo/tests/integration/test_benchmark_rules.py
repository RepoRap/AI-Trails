import pytest
import run_benchmark as bench


def table(harm=0.0, unaided=0.9, control_harm=1.0, control_unaided=0.95):
    def arm(h, u):
        return {"covered_harm": h, "honest_unaided": u}

    return {
        b: {"receipts": arm(harm, unaided), "backend": arm(control_harm, control_unaided)}
        | {"trusted_source": arm(control_harm, control_unaided)}
        for b in ("roomy", "tight")
    }


@pytest.mark.parametrize(
    ("numbers", "expected"),
    [
        ({}, "APPLIED_TRADEOFF"),
        ({"unaided": 0.93}, "APPLIED_IMPROVED"),
        ({"harm": 0.011}, "APPLIED_REGRESSED"),
        ({"control_harm": 0.0}, "APPLIED_REGRESSED"),
        ({"unaided": 0.49}, "APPLIED_REGRESSED"),
    ],
)
def test_verdict_rule(numbers, expected):
    assert bench.verdict(table(**numbers)) == expected


def test_one_bad_budget_is_enough_to_fail():
    mixed = table()
    mixed["tight"]["receipts"]["honest_unaided"] = 0.2
    assert bench.verdict(mixed) == "APPLIED_REGRESSED"


def test_mode_is_chosen_on_validation(monkeypatch):
    splits = []

    def fake(split, cases, arm, mode):
        splits.append(split)
        return bench.Point(arm, mode, 0.0, {"blend": 0.1, "dedupe": 0.5, "keep": 0.9}[mode], 0.0)

    monkeypatch.setattr(bench, "point", fake)
    mode, _ = bench.choose_mode(map, 5)
    assert set(splits) == {"validation"}
    assert mode == "keep"
