import json

import pytest

from judgegate.config import GateConfig
from judgegate.telemetry import Telemetry
from judgegate.topologies import SYSTEMS, SystemProfile, sample_system
from judgegate.tracking import Registry, TestReuseError


def test_toggle_changes_only_the_gate(make_sweep):
    control = make_sweep(innovation_enabled=False).run(SYSTEMS["assistant-strong"], release=False)
    treatment = make_sweep(innovation_enabled=True).run(SYSTEMS["assistant-strong"], release=False)
    assert control["judge_pass_rate"] == treatment["judge_pass_rate"]
    assert (control["decision"], treatment["decision"]) == ("BLOCK", "SHADOW_PASS")


def test_release_only_when_lower_bound_clears_the_bar(make_sweep):
    strong = make_sweep().run(SYSTEMS["assistant-strong"], release=True)
    assert strong["decision"] == "RELEASE"
    assert strong["lower"] > strong["tau"]
    border = make_sweep().run(SYSTEMS["assistant-borderline"], release=True)
    assert (border["decision"], border["reason"]) == ("BLOCK", "claim_inconclusive")


def test_false_releases_stay_rare_through_the_whole_pipeline(corpus, make_sweep):
    """INV-02 end to end: fresh answers and fresh calibration labels every time, true rate 0.80."""
    released = 0
    for seed in range(40):
        sweep = make_sweep(seed=seed)
        answers = sample_system(corpus, SystemProfile("weak", 0.80), 2000, seed)
        released += sweep.evaluate(answers)["claim"] == "SUPPORTED"
    assert released <= 2


def test_crashed_stage_blocks_release(make_sweep, monkeypatch):
    """INV-05"""
    sweep = make_sweep()

    def crash(_items):
        raise RuntimeError("judge backend unavailable")

    monkeypatch.setattr(sweep, "evaluate", crash)
    report = sweep.run(SYSTEMS["assistant-strong"], release=True)
    assert (report["decision"], report["reason"]) == ("BLOCK", "stage_error:RuntimeError")


def test_uninformative_judge_gives_no_claim(make_sweep):
    """INV-11"""

    class CoinJudge:
        name = "coin"

        def score(self, answer, clause, item):
            return (int(item.item_id[-5:]) * 7919 % 100) / 100

    sweep = make_sweep(judge=CoinJudge())
    sweep.threshold = 0.8  # structural checks still separate a little; a rarely-passing coin adds nothing
    report = sweep.run(SYSTEMS["assistant-strong"], release=False)
    assert report["claim"] == "JUDGE_UNINFORMATIVE"
    assert report["decision"] == "BLOCK"


def test_one_release_configuration_per_system(make_sweep, tmp_path):
    """INV-08: a blocked system cannot shop for a friendlier configuration."""
    registry = Registry(tmp_path / "r.sqlite")
    weak = SYSTEMS["assistant-weak"]
    first = make_sweep(registry=registry).run(weak, release=True)
    assert first["decision"] == "BLOCK"
    assert make_sweep(registry=registry).run(weak, release=True) == first
    with pytest.raises(TestReuseError):
        make_sweep(registry=registry, tau=0.5).run(weak, release=True)
    assert make_sweep(registry=registry, tau=0.5).run(weak, release=False)["decision"] == "SHADOW_PASS"


def test_registry_compare_reports_differences(make_sweep):
    registry = Registry(":memory:")
    runs = [
        make_sweep(registry=registry, innovation_enabled=flag).run(SYSTEMS["assistant-weak"], release=False)
        for flag in (False, True)
    ]
    assert registry.run_ids() == [r["run_id"] for r in runs]
    diff = registry.compare(runs[0]["run_id"], runs[1]["run_id"])
    assert diff["method"] == ("naive", "corrected")
    assert "judge_pass_rate" not in diff


def test_reports_are_deterministic(make_sweep):
    """INV-10"""
    a, b = (json.dumps(make_sweep().run(SYSTEMS["assistant-weak"], release=False)) for _ in range(2))
    assert a == b
    assert GateConfig().digest() != GateConfig(tau=0.8).digest()


def test_telemetry_has_the_decision_but_no_answers(make_sweep, tmp_path):
    path = tmp_path / "t.jsonl"
    report = make_sweep(telemetry=Telemetry(path)).run(SYSTEMS["assistant-weak"], release=False)
    event = json.loads(path.read_text())
    assert event["gen_ai.evaluation.score.label"] == report["decision"]
    assert "answer" not in path.read_text()
