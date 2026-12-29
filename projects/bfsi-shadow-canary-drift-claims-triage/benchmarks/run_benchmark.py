"""Run lengths on clean streams and detection delays on shifted ones, for all four alarm rules.

The tuned cut-off and the effect on the two models come from the validation split. Run lengths and
delays come from `--split` (test).
"""

import argparse
import json
import os
import platform
import statistics
import sys
import time
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from canarywatch import config  # noqa: E402
from canarywatch.concepts.monitors import BettingMonitor, KSMonitor, Monitor, PSIMonitor  # noqa: E402
from canarywatch.domain import COLUMNS, Array  # noqa: E402
from canarywatch.synthetic import COVERED, SHIFTS, generate  # noqa: E402
from canarywatch.topologies import calibration_rows, fit_baseline  # noqa: E402

ARMS = ("ks", "psi", "ks_tuned", "betting")
HORIZON = 12_000
CHANGE_AT = 500
MAX_DELAY = 1500
TOLERATED = 0.9  # INV-03: the run length may fall at most 10% short of its nominal value
# Columns a correct alarm may name. The two scores follow from the features, so they count as well.
MOVED = {
    "ring": {"garage_distance"},
    "ramp": {"garage_distance"},
    "silent_update": {"candidate_score"},
    "seasonal": {"night_incident"},
}


def make(arm: str, calibration: Array, tuned: float) -> Monitor:
    factories: dict[str, Callable[[], Monitor]] = {
        "ks": lambda: KSMonitor(calibration),
        "psi": lambda: PSIMonitor(calibration),
        "ks_tuned": lambda: KSMonitor(calibration, tuned),
        "betting": lambda: BettingMonitor(calibration),
    }
    return factories[arm]()


def first_alarm(monitor: Monitor, rows: Array) -> int | None:
    for number, row in enumerate(rows, 1):
        if monitor.observe(row):
            return number
    return None


def job(task: tuple) -> dict:
    """One stream. Every stream has its own calibration draw, so its luck is averaged over too."""
    split, stream, shift, arms, size, tuned = task
    length = HORIZON if shift is None else CHANGE_AT + MAX_DELAY
    rows = fit_baseline().batch_rows(generate(split, stream, length, shift, CHANGE_AT if shift else 0))
    calibration = calibration_rows(size, stream)
    out = {}
    for arm in arms:
        monitor = make(arm, calibration, tuned)
        alarm = first_alarm(monitor, rows)
        out[arm] = (alarm, [COLUMNS[c] for c in monitor.suspects()] if alarm else [])
    return out


def peak_curve(stream: int) -> list[float]:
    """Running maximum of the KS distance on one clean validation stream."""
    rows = fit_baseline().batch_rows(generate("validation", 1000 + stream, HORIZON))
    monitor = KSMonitor(calibration_rows(config.CALIBRATION_CLAIMS, 1000 + stream), float("inf"))
    peaks, top = [], 0.0
    for number, row in enumerate(rows, 1):
        monitor.observe(row)
        if number % config.CHECK_EVERY == 0:
            top = max(top, monitor.evidence)
            peaks.append(top)
    return peaks


def run_length(alarms: list[int | None]) -> dict:
    """Claims watched per false alarm. Streams that never alarm still count their claims."""
    count = sum(a is not None for a in alarms)
    estimate = sum(HORIZON if a is None else a for a in alarms) / max(count, 1)
    spread = 1.96 / max(count, 1) ** 0.5
    return {
        "streams": len(alarms),
        "false_alarms": count,
        "claims_per_false_alarm": round(estimate, 1),
        "low_95": round(estimate * (1 - spread), 1),
        "high_95": round(estimate * (1 + spread), 1),
        "alarm_within_2000": round(sum(a is not None and a <= 2000 for a in alarms) / len(alarms), 4),
    }


def tune(pool: ProcessPoolExecutor, streams: int) -> float:
    """Lowest cut-off whose run length on clean validation streams reaches the target."""
    curves = np.array(list(pool.map(peak_curve, range(streams), chunksize=4)))
    for limit in np.arange(1.0, 4.0, 0.01):
        crossed = curves > limit
        first = [(int(c.argmax()) + 1) * config.CHECK_EVERY if c.any() else None for c in crossed]
        if run_length(first)["claims_per_false_alarm"] >= config.TARGET_RUN_LENGTH:
            return round(float(limit), 2)
    raise RuntimeError("no cut-off reaches the target run length")


def detection(outcomes: list[tuple[int | None, list[str]]], shift: str) -> dict:
    kept = [(a, s) for a, s in outcomes if a is None or a > CHANGE_AT]
    if not kept:
        raise RuntimeError("every stream alarmed before the shift")
    delays = [MAX_DELAY if a is None else a - CHANGE_AT for a, _ in kept]
    named = [set(s) for a, s in kept if a is not None]
    result = {
        "streams_counted": len(kept),
        "found": round(sum(a is not None for a, _ in kept) / len(kept), 4),
        "mean_delay": round(statistics.fmean(delays), 1),
        "median_delay": statistics.median(delays),
        "p90_delay": round(float(np.quantile(delays, 0.9)), 1),
    }
    if shift in MOVED and named:
        result["names_moved_column"] = round(sum(bool(n & MOVED[shift]) for n in named) / len(named), 4)
    return result


def recall(shift: str | None) -> dict:
    """Share of fraud each model sends to an investigator once a shift is fully in place."""
    base = fit_baseline()
    batch = generate("validation", 9999, 42_000, shift, 0)
    keep = np.arange(len(batch.fraud)) >= 2000
    fraud = keep & (batch.fraud == 1)
    clean = keep & (batch.fraud == 0)
    old = base.incumbent.score(batch.features) >= config.REFER_THRESHOLD
    new = base.candidate.score(batch.features) + batch.candidate_offset >= config.REFER_THRESHOLD
    return {
        "incumbent_recall": round(float(old[fraud].mean()), 4),
        "candidate_recall": round(float(new[fraud].mean()), 4),
        "candidate_false_referrals": round(float(new[clean].mean()), 4),
    }


def timing(tuned: float) -> dict:
    rows = fit_baseline().batch_rows(generate("validation", 1, 2000))
    out = {}
    for arm in ARMS:
        monitor = make(arm, calibration_rows(), tuned)
        spans = []
        for row in rows:
            start = time.perf_counter_ns()
            monitor.observe(row)
            spans.append((time.perf_counter_ns() - start) / 1000)
        out[arm] = {
            "mean_us": round(statistics.fmean(spans), 1),
            "p95_us": round(float(np.quantile(spans, 0.95)), 1),
        }
    return out


def verdict(clean: dict, shifts: dict) -> str:
    treated = clean["betting"]
    if treated["claims_per_false_alarm"] < TOLERATED * config.TARGET_RUN_LENGTH:
        return "APPLIED_REGRESSED"
    if any(shifts[s]["betting"]["found"] < 0.9 for s in COVERED):
        return "APPLIED_REGRESSED"
    longer = treated["claims_per_false_alarm"] > clean["ks"]["claims_per_false_alarm"]
    quick = all(shifts[s]["betting"]["mean_delay"] <= shifts[s]["ks_tuned"]["mean_delay"] for s in COVERED)
    return "APPLIED_IMPROVED" if longer and quick else "APPLIED_TRADEOFF"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--split", choices=("validation", "test"), default="test")
    parser.add_argument("--streams", type=int, default=200)
    args = parser.parse_args()
    n, size = args.streams, config.CALIBRATION_CLAIMS
    fit_baseline()
    with ProcessPoolExecutor(max_workers=2) as pool:
        tuned = tune(pool, 200)

        def batch(shift: str | None, arms: tuple, calibration: int, count: int) -> list[dict]:
            tasks = [(args.split, i, shift, arms, calibration, tuned) for i in range(count)]
            return list(pool.map(job, tasks, chunksize=4))

        null = batch(None, ARMS, size, 2 * n)
        clean = {arm: run_length([o[arm][0] for o in null]) for arm in ARMS}
        small = {
            str(m): run_length([o["betting"][0] for o in batch(None, ("betting",), m, n)]) for m in (30, 100)
        }
        shifts = {}
        for shift in SHIFTS:
            found = batch(shift, ARMS, size, n)
            shifts[shift] = {arm: detection([o[arm] for o in found], shift) for arm in ARMS}
    effects = {name: recall(None if name == "none" else name) for name in ("none", *SHIFTS)}
    results = {
        "split": args.split,
        "seed": config.SEED,
        "target_run_length": config.TARGET_RUN_LENGTH,
        "tuned_ks_limit": tuned,
        "clean": clean,
        "betting_by_calibration_size": {**small, str(size): clean["betting"]},
        "shifts": shifts,
        "covered_shifts": list(COVERED),
        "model_effects": effects,
        "verdict": verdict(clean, shifts),
        "timing": timing(tuned),
        "environment": {
            "python": platform.python_version(),
            "numpy": np.__version__,
            "machine": platform.machine(),
            "cpus": os.cpu_count(),
        },
    }
    args.out.write_text(json.dumps(results, indent=1) + "\n")
    print(results["verdict"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
