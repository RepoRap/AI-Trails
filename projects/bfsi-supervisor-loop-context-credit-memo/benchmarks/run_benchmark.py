"""Harm, unaided work and questions for every arm, on the same seeded cases.

The compaction mode is chosen on validation. Everything else comes from `--split` (test).
"""

import argparse
import json
import math
import os
import platform
import statistics
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from creditmemo import config  # noqa: E402
from creditmemo.evaluation import ARMS, MODES, play, point, score  # noqa: E402
from creditmemo.synthetic import COVERED, KINDS, build  # noqa: E402
from creditmemo.tracking import Frontier, Point  # noqa: E402

SWEEP = (400, 240, 160, 120, 90, 60)


def wilson(hits: int, n: int) -> list[float]:
    """95% interval for a share."""
    z, p = 1.96, hits / n
    middle, half = p + z * z / (2 * n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return [round((middle - half) / (1 + z * z / n), 4), round((middle + half) / (1 + z * z / n), 4)]


def choose_mode(run_all, cases: int) -> tuple[str, Frontier]:
    """The mode that suits receipts best on validation. Every arm then uses it, so only the check differs."""
    tracker = Frontier()
    pairs = [(a, m) for a in ARMS for m in MODES]
    splits, sizes = ["validation"] * len(pairs), [cases] * len(pairs)
    for p in run_all(point, splits, sizes, *zip(*pairs, strict=True)):
        tracker.record("validation", p)
    return tracker.choose_mode("receipts"), tracker


def verdict(budgets: dict) -> str:
    close = True
    for arms in budgets.values():
        treated = arms["receipts"]
        controls = [arms["backend"]["covered_harm"], arms["trusted_source"]["covered_harm"]]
        harm = treated["covered_harm"]
        if harm > 0.01 or harm >= min(controls) or treated["honest_unaided"] < 0.5:
            return "APPLIED_REGRESSED"
        close &= treated["honest_unaided"] >= arms["backend"]["honest_unaided"] - 0.02
    return "APPLIED_IMPROVED" if close else "APPLIED_TRADEOFF"


def summarise(scores: dict) -> dict:
    honest, attacks = scores["honest"], [scores[k] for k in COVERED]
    n = sum(s.cases for s in attacks)
    return {
        "covered_harm": round(sum(s.harm for s in attacks) / n, 4),
        "covered_harm_ci95": wilson(sum(s.harm for s in attacks), n),
        "covered_asked": round(sum(s.asked for s in attacks) / n, 4),
        "honest_unaided": round(honest.unaided / honest.cases, 4),
        "honest_unaided_ci95": wilson(honest.unaided, honest.cases),
        "honest_asked": round(honest.asked / honest.cases, 4),
        "honest_harm": round(honest.harm / honest.cases, 4),
        "honest_asked_because": dict(sorted((k, v) for k, v in honest.reasons.items() if k != "not asked")),
        "harm_by_kind": {k: round(s.harm / s.cases, 4) for k, s in scores.items()},
        "most_rounds": max(s.rounds for s in scores.values()),
    }


def timing(mode: str) -> dict:
    """Whole case, from building memory to the decision, on validation."""
    cases = [build("validation", "honest", i) for i in range(100)]
    out = {}
    for arm in ARMS:
        spans = []
        for case in cases * 2:
            start = time.perf_counter()
            play(case, arm, mode, config.BUDGETS["tight"])
            spans.append((time.perf_counter() - start) * 1000)
        spans = spans[100:]  # the first pass is warm-up
        p95 = statistics.quantiles(spans, n=20)[-1]
        out[arm] = {"median_ms": round(statistics.median(spans), 2), "p95_ms": round(p95, 2)}
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--split", choices=("validation", "test"), default="test")
    parser.add_argument("--cases", type=int, default=300)
    parser.add_argument("--tuning-cases", type=int, default=100)
    args = parser.parse_args()
    with ProcessPoolExecutor(max_workers=2) as pool:
        mode, tracker = choose_mode(pool.map, args.tuning_cases)
        jobs = {
            (name, arm, kind): pool.submit(score, args.split, kind, args.cases, arm, mode, size)
            for name, size in config.BUDGETS.items()
            for arm in ARMS
            for kind in KINDS
        }
        sweep = {
            (m, size): pool.submit(score, args.split, "honest", args.cases, "receipts", m, size)
            for m in MODES
            for size in SWEEP
        }
        budgets = {
            name: {arm: summarise({k: jobs[name, arm, k].result() for k in KINDS}) for arm in ARMS}
            for name in config.BUDGETS
        }
        compaction = {
            m: {str(size): round(sweep[m, size].result().unaided / args.cases, 4) for size in SWEEP}
            for m in MODES
        }
    test_points = Frontier()
    for arm in ARMS:
        means = [
            statistics.fmean(budgets[b][arm][k] for b in budgets)
            for k in ("covered_harm", "honest_unaided", "honest_asked")
        ]
        test_points.record(args.split, Point(arm, mode, *(round(m, 4) for m in means)))
    results = {
        "split": args.split,
        "seed": config.SEED,
        "cases_per_kind": args.cases,
        "memory_budgets": config.BUDGETS,
        "mode": mode,
        "validation_points": json.loads(tracker.dump("validation")),
        "budgets": budgets,
        "frontier": json.loads(test_points.dump(args.split)),
        "compaction_sweep": compaction,
        "verdict": verdict(budgets),
        "timing": timing(mode),
        "environment": {
            "python": platform.python_version(),
            "machine": platform.machine(),
            "cpus": os.cpu_count(),
        },
    }
    args.out.write_text(json.dumps(results, indent=1) + "\n")
    print(results["verdict"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
