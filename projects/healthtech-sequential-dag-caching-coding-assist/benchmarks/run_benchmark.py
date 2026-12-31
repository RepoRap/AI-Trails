"""Calls saved and wrong answers served, for every reuse rule on the same notes.

The tuned cut-off comes from the validation split. Everything else comes from `--split` (test).
"""

import argparse
import json
import os
import platform
import statistics
import sys
import time
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from codecache import config  # noqa: E402
from codecache.concepts.cache import PerQueryPolicy, Policy, ThresholdPolicy  # noqa: E402
from codecache.concepts.deid import deidentify  # noqa: E402
from codecache.concepts.surplus import BudgetPolicy  # noqa: E402
from codecache.providers import RuleCoder  # noqa: E402
from codecache.reference import embedder  # noqa: E402
from codecache.synthetic import COVERED, SCENARIOS, generate  # noqa: E402

ARMS = ("exact", "fixed", "fixed_tuned", "per_query", "budget", "budget_trust_identical")
NOTES = 6000
CHANGE_AT = 3000
TUNING_STREAMS = 12
GRID = [round(0.80 + 0.01 * i, 2) for i in range(16)]
STREAMS_OVER_LIMIT = 0.10


def make(arm: str, tuned: float) -> Policy:
    factories: dict[str, Callable[[], Policy]] = {
        "exact": lambda: ThresholdPolicy(1.0),
        "fixed": ThresholdPolicy,
        "fixed_tuned": lambda: ThresholdPolicy(tuned),
        "per_query": PerQueryPolicy,
        "budget": BudgetPolicy,
        "budget_trust_identical": lambda: BudgetPolicy(trust_identical=True),
    }
    return factories[arm]()


def prepare(split: str, stream: int, scenario: str) -> dict:
    """De-identified notes, their vectors, the coder's answers and the true codes."""
    data = generate(split, stream, NOTES, scenario, CHANGE_AT)
    embed, coder = embedder(), RuleCoder()
    texts, fresh = [], []
    for i, request in enumerate(data.requests):
        coder.updated = scenario == "silent_update" and i >= CHANGE_AT
        texts.append(deidentify(request.note, request.patient_name))
        fresh.append(coder.code(texts[-1]))
    return {
        "refs": [r.request_id for r in data.requests],
        "texts": texts,
        "vectors": [embed(t) for t in texts],
        "fresh": fresh,
        "truth": data.codes,
        "family": data.family,
    }


def serve(policy: Policy, notes: dict) -> dict:
    """Run one reuse rule over one stream. The rule sees the coder's answer only when it calls it."""
    routes: Counter[str] = Counter()
    wrong_by_family: Counter[str] = Counter()
    late_wrong = wrong_truth = 0
    for i, (ref, text, vector, fresh) in enumerate(
        zip(notes["refs"], notes["texts"], notes["vectors"], notes["fresh"], strict=True)
    ):
        decision = policy.decide(ref, text, vector)
        routes[decision.route] += 1
        hit = decision.route == "hit"
        if hit and decision.cached != fresh:
            wrong_by_family[notes["family"][i]] += 1
            late_wrong += i >= CHANGE_AT
        wrong_truth += (decision.cached if hit else fresh) != notes["truth"][i]
        policy.learn(decision, text, vector, None if hit else fresh)
    wrong = sum(wrong_by_family.values())
    return {
        "saved": routes["hit"] / NOTES,
        "audits": routes["audit"] / NOTES,
        "error": wrong / NOTES,
        "late_error": late_wrong / (NOTES - CHANGE_AT),
        "error_among_reused": wrong / max(routes["hit"], 1),
        "final_error_against_truth": wrong_truth / NOTES,
        "chronic_error": wrong_by_family["chronic"] / max(notes["family"].count("chronic"), 1),
        "injury_error": wrong_by_family["injury"] / max(notes["family"].count("injury"), 1),
    }


def job(task: tuple) -> dict:
    split, stream, scenario, tuned = task
    notes = prepare(split, stream, scenario)
    repeats = 1 - len(set(notes["texts"])) / NOTES
    coder_error = float(np.mean([f != t for f, t in zip(notes["fresh"], notes["truth"], strict=True)]))
    arms = {arm: serve(make(arm, tuned), notes) for arm in ARMS}
    return {"arms": arms, "identical_repeats": repeats, "coder_error": coder_error}


def tuning_errors(stream: int) -> list[float]:
    notes = prepare("validation", stream, "steady")
    return [serve(ThresholdPolicy(t), notes)["error"] for t in GRID]


def tune(errors: list[list[float]]) -> float:
    """Lowest cut-off whose average served error is within budget."""
    average = np.mean(errors, axis=0)
    for threshold, error in zip(GRID, average, strict=True):
        if error <= config.BUDGET:
            return threshold
    raise RuntimeError("no cut-off meets the budget")


def summarise(runs: list[dict]) -> dict:
    out: dict[str, object] = {}
    for arm in ARMS:
        values = [r["arms"][arm] for r in runs]
        summary = {k: round(statistics.fmean(v[k] for v in values), 5) for k in values[0]}
        errors, saved = [v["error"] for v in values], [v["saved"] for v in values]
        half = 1.96 / len(values) ** 0.5
        summary["saved_ci95"] = round(half * statistics.stdev(saved), 5) if len(values) > 1 else 0.0
        summary["worst_error"] = round(max(errors), 5)
        summary["streams_over_budget"] = sum(e > config.BUDGET for e in errors)
        out[arm] = summary
    return {
        "streams": len(runs),
        "identical_repeats": round(statistics.fmean(r["identical_repeats"] for r in runs), 4),
        "coder_error": round(statistics.fmean(r["coder_error"] for r in runs), 5),
        "arms": out,
    }


def verdict(scenarios: dict) -> str:
    best = True
    for name in COVERED:
        arms, streams = scenarios[name]["arms"], scenarios[name]["streams"]
        treated = arms["budget"]
        if (
            treated["error"] > config.BUDGET
            or treated["streams_over_budget"] > STREAMS_OVER_LIMIT * streams
            or treated["saved"] < arms["exact"]["saved"]
        ):
            return "APPLIED_REGRESSED"
        # The variant that trusts identical text is this project's own and is not a rival arm.
        rivals = [a for a in ("exact", "fixed", "fixed_tuned", "per_query") if within(arms[a])]
        best &= all(treated["saved"] >= arms[a]["saved"] for a in rivals)
    return "APPLIED_IMPROVED" if best else "APPLIED_TRADEOFF"


def within(arm: dict) -> bool:
    return bool(arm["error"] <= config.BUDGET)


def timing(tuned: float) -> dict:
    notes = prepare("validation", 0, "steady")
    out = {}
    for arm in ARMS:
        policy, spans = make(arm, tuned), []
        for ref, text, vector, fresh in zip(
            notes["refs"], notes["texts"], notes["vectors"], notes["fresh"], strict=True
        ):
            start = time.perf_counter_ns()
            decision = policy.decide(ref, text, vector)
            policy.learn(decision, text, vector, None if decision.route == "hit" else fresh)
            spans.append((time.perf_counter_ns() - start) / 1000)
        out[arm] = {
            "mean_us": round(statistics.fmean(spans), 1),
            "p95_us": round(float(np.quantile(spans, 0.95)), 1),
        }
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--split", choices=("validation", "test"), default="test")
    parser.add_argument("--streams", type=int, default=24)
    args = parser.parse_args()
    embedder()
    with ProcessPoolExecutor(max_workers=2) as pool:
        tuned = tune(list(pool.map(tuning_errors, range(TUNING_STREAMS))))
        scenarios = {}
        for scenario in SCENARIOS:
            tasks = [(args.split, i, scenario, tuned) for i in range(args.streams)]
            scenarios[scenario] = summarise(list(pool.map(job, tasks)))
    results = {
        "split": args.split,
        "seed": config.SEED,
        "budget": config.BUDGET,
        "notes_per_stream": NOTES,
        "fixed_threshold": config.FIXED_THRESHOLD,
        "tuned_threshold": tuned,
        "covered": list(COVERED),
        "scenarios": scenarios,
        "verdict": verdict(scenarios),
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
