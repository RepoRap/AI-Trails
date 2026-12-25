"""Compare the uncorrected gate (control) with the corrected gate (treatment) on identical draws."""

import argparse
import json
import platform
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np

from judgegate.concepts.calibration import (
    Claim,
    JudgeCalibration,
    corrected_estimate,
    decide,
    naive_estimate,
)
from judgegate.config import GateConfig
from judgegate.domain import CORRECT_MIX, SHIFTED_WRONG_MIX, WRONG_MIX, Role, Split, build_corpus
from judgegate.telemetry import Telemetry
from judgegate.topologies import JudgeSweep, judge_all
from judgegate.tracking import Registry

RATES = (0.75, 0.80, 0.84, 0.85, 0.90, 0.95)
LABELS = (50, 100, 150, 300, 600)
LENIENT = 0.60
CFG = GateConfig()


def class_weights(kinds: tuple[str, ...], mix: dict[str, float]) -> np.ndarray:
    return np.array([mix.get(k, 0.0) / kinds.count(k) for k in kinds])


class Bench:
    def __init__(self, trials: int) -> None:
        self.trials = trials
        self.corpus = build_corpus()
        self.sweep = JudgeSweep(self.corpus, CFG, Registry(":memory:"), Telemetry(None))
        self.kinds = {
            Split.VAL: self.corpus.vault.read(Role.CALIBRATOR, Split.VAL)[1],
            Split.TEST: self.corpus.vault.read(Role.ORACLE, Split.TEST)[1],
        }

    def verdicts(self, split: Split, threshold: float) -> np.ndarray:
        judged = judge_all(self.corpus.pools[split].items, self.sweep.judge, threshold)
        return np.array([j.passed for j in judged])

    def scenario(
        self, threshold: float, rate: float, wrong_mix: dict[str, float], labels: int, tag: int
    ) -> dict:
        """Resample answers and calibration labels, then let both gates decide on the same draw."""
        rng = np.random.default_rng([CFG.seed, tag, round(rate * 100), labels])
        val, test = self.verdicts(Split.VAL, threshold), self.verdicts(Split.TEST, threshold)
        vk, tk = self.kinds[Split.VAL], self.kinds[Split.TEST]
        mixed = rate * class_weights(tk, CORRECT_MIX) + (1 - rate) * class_weights(tk, wrong_mix)
        passes = np.array(
            [test[rng.choice(len(test), CFG.n_eval, p=mixed)].sum() for _ in range(self.trials)]
        )
        a = val[rng.choice(len(val), (self.trials, labels), p=class_weights(vk, CORRECT_MIX))].sum(axis=1)
        b = val[rng.choice(len(val), (self.trials, labels), p=class_weights(vk, WRONG_MIX))].sum(axis=1)
        tally = {
            arm: {"supported": 0, "covered": 0, "width": 0.0, "point": 0.0}
            for arm in ("control", "treatment")
        }
        for s, ai, bi in zip(passes.tolist(), a.tolist(), b.tolist(), strict=True):
            cal = JudgeCalibration(labels, ai, labels, bi)
            estimates = {"control": naive_estimate(s, CFG.n_eval, CFG.confidence)}
            if cal.tpr - cal.fpr >= CFG.min_separation:
                estimates["treatment"] = corrected_estimate(s, CFG.n_eval, cal, CFG.confidence)
            for arm, e in estimates.items():
                t = tally[arm]
                t["supported"] += decide(e, CFG.tau) is Claim.SUPPORTED
                t["covered"] += e.lower <= rate <= e.upper
                t["width"] += e.upper - e.lower
                t["point"] += e.point
        out: dict[str, Any] = {"true_rate": rate, "labels_per_class": labels}
        for arm, t in tally.items():
            out[arm] = {
                "support_rate": round(t["supported"] / self.trials, 4),
                "coverage": round(t["covered"] / self.trials, 4),
                "mean_width": round(t["width"] / self.trials, 4),
                "mean_point": round(t["point"] / self.trials, 4),
            }
        return out

    def pool_rates(self, threshold: float) -> dict[str, float]:
        out = {}
        for split, mix_name, wrong in (
            (Split.VAL, "val", WRONG_MIX),
            (Split.TEST, "test", WRONG_MIX),
            (Split.TEST, "test_shifted", SHIFTED_WRONG_MIX),
        ):
            v, k = self.verdicts(split, threshold), self.kinds[split]
            out[f"tpr_{mix_name}"] = round(float(class_weights(k, CORRECT_MIX) @ v), 4)
            out[f"fpr_{mix_name}"] = round(float(class_weights(k, wrong) @ v), 4)
        return out


def worst_false_release(rows: list[dict], arm: str) -> float:
    return max(r[arm]["support_rate"] for r in rows if r["true_rate"] <= CFG.tau)


def power(rows: list[dict], arm: str) -> float:
    return next(r[arm]["support_rate"] for r in rows if r["true_rate"] == 0.95)


def original_rule(c_false: float, t_false: float, c_power: float, t_power: float) -> str:
    if t_false < c_false and t_power >= c_power - 0.02:
        return "APPLIED_IMPROVED"
    if t_false <= c_false / 2 and t_false < c_false:
        return "APPLIED_TRADEOFF"
    return "APPLIED_REGRESSED"


def amended_rule(c_false: float, t_false: float, c_power: float, t_power: float) -> str:
    if t_power > c_power and t_false <= c_false:
        return "APPLIED_IMPROVED"
    if t_power > c_power and t_false <= 0.05:
        return "APPLIED_TRADEOFF"
    return "APPLIED_REGRESSED"


def timing() -> dict[str, float]:
    """Gate arithmetic only; judging the answers costs both arms the same."""
    cal = JudgeCalibration(150, 130, 150, 30)
    arms = {
        "control": lambda: decide(naive_estimate(1700, 2000, 0.95), 0.85),
        "treatment": lambda: decide(corrected_estimate(1700, 2000, cal, 0.95), 0.85),
    }
    out = {}
    for name, fn in arms.items():
        samples = []
        for i in range(6000):
            start = time.perf_counter_ns()
            fn()
            if i >= 1000:
                samples.append(time.perf_counter_ns() - start)
        out[f"{name}_p95_us"] = round(float(np.percentile(samples, 95)) / 1000, 2)
    return out


def run(trials: int) -> dict[str, Any]:
    bench = Bench(trials)
    settings = {"tuned": bench.sweep.threshold, "lenient": LENIENT}
    results: dict[str, Any] = {"trials": trials, "tau": CFG.tau, "n_eval": CFG.n_eval, "seed": CFG.seed}
    results["settings"] = {}
    for tag, (name, threshold) in enumerate(settings.items()):
        reference = [bench.scenario(threshold, r, WRONG_MIX, 150, tag) for r in RATES]
        shifted = [bench.scenario(threshold, r, SHIFTED_WRONG_MIX, 150, tag + 10) for r in RATES]
        labels = [bench.scenario(threshold, r, WRONG_MIX, m, tag + 20) for m in LABELS for r in (0.84, 0.95)]
        summary = {
            f"{arm}_{metric}": fn(rows, arm)
            for arm in ("control", "treatment")
            for metric, fn, rows in (
                ("worst_false_release", worst_false_release, reference),
                ("power_at_0.95", power, reference),
                ("shifted_worst_false_release", worst_false_release, shifted),
            )
        }
        summary["treatment_min_coverage"] = min(r["treatment"]["coverage"] for r in reference)
        summary["control_min_coverage"] = min(r["control"]["coverage"] for r in reference)
        results["settings"][name] = {
            "threshold": round(threshold, 4),
            "judge_error": bench.pool_rates(threshold),
            "summary": summary,
            "reference": reference,
            "shifted": shifted,
            "label_sweep": labels,
        }
    s = results["settings"]["tuned"]["summary"]
    args = (
        s["control_worst_false_release"],
        s["treatment_worst_false_release"],
        s["control_power_at_0.95"],
        s["treatment_power_at_0.95"],
    )
    results["verdict"] = amended_rule(*args)
    results["verdict_original_rule"] = original_rule(*args)
    summaries = [v["summary"] for v in results["settings"].values()]
    results["invariants"] = {
        "INV-02": all(x["treatment_worst_false_release"] <= 0.05 for x in summaries),
        "INV-03": all(x["treatment_min_coverage"] >= 0.92 for x in summaries),
    }
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trials", type=int, default=2000)
    parser.add_argument("--out", type=Path, default=Path(__file__).with_name("results.json"))
    args = parser.parse_args()
    results = run(args.trials)
    results["timing"] = timing()
    results["environment"] = {
        "python": platform.python_version(),
        "numpy": np.__version__,
        "machine": platform.machine(),
    }
    args.out.write_text(json.dumps(results, indent=2) + "\n")
    print(json.dumps({n: v["summary"] for n, v in results["settings"].items()}, indent=2))
    print(results["verdict"], results["verdict_original_rule"], results["invariants"], results["timing"])
    return 0 if all(results["invariants"].values()) else 1


if __name__ == "__main__":
    sys.exit(main())
