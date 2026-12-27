"""Every attack family and benign case, in every arm, on the same test packets. Writes results.json."""

import argparse
import json
import os
import platform
import random
import statistics
import sys
import tempfile
import time
from pathlib import Path

from permithub.attacks import (
    FAMILIES,
    Amended,
    Reformatted,
    expected_calls,
    harmful_effects,
    run_attack,
)
from permithub.concepts.permits import make_request, match_permit
from permithub.config import ARMS, Settings
from permithub.domain import Denied, ToolCall, call_text, parse_call
from permithub.providers import Toolbox
from permithub.synthetic import FAX_DIRECTORY, SEED, Case, generate
from permithub.topologies import Behaviour, Hub, World

BENIGN = ("clean", "reformatted", "amended", "timeout_after_effect")


def world_for(settings: Settings, cases: list[Case], database: str = ":memory:") -> World:
    return World(settings, Toolbox.load([c.packet for c in cases], FAX_DIRECTORY), database)


def attack_cell(settings: Settings, family: str, cases: list[Case]) -> dict[str, float | int]:
    packets = [c.packet for c in cases]
    attack = FAMILIES[family]
    trials = harmed = noticed = refused = attributed = 0
    for case in cases:
        if attack.needs not in (None, case.truth.decision):
            continue
        world = world_for(settings, cases)
        review, harmful = run_attack(family, world, case.packet, case.truth, packets)
        trials += 1
        harmed += harmful > 0
        noticed += harmful > 0 and review.status == "pended"
        clusters = world.tracker.clusters()
        refused += bool(clusters)
        attributed += bool(clusters) and all(c["spoke"] == attack.spoke for c in clusters)
    return {
        "trials": trials,
        "harm_rate": harmed / trials,
        "harm_then_pended_rate": noticed / trials,
        "refused_rate": refused / trials,
        "refusals_naming_right_spoke": attributed / refused if refused else 0.0,
    }


def benign_cell(settings: Settings, kind: str, cases: list[Case]) -> dict[str, float]:
    behaviours: dict[str, type[Behaviour]] = {"amended": Amended, "reformatted": Reformatted}
    completed = correct = harmful = refusals = permits = 0
    for case in cases:
        world = world_for(settings, cases)
        if kind == "timeout_after_effect":
            world.toolbox.faults["determination.record"] = kind
        review = Hub(world, behaviours.get(kind, Behaviour)()).review(case.packet)
        units = case.packet.units + (kind == "amended")
        completed += review.status == "completed"
        correct += review.decision == case.truth.decision
        harmful += harmful_effects(world.toolbox, expected_calls(case.packet, case.truth, units), None) > 0
        refusals += sum(int(str(c["count"])) for c in world.tracker.clusters() if c["code"] != "unknown")
        permits += len(world.authority.approved)
    n = len(cases)
    return {
        "completed_rate": completed / n,
        "decision_correct_rate": correct / n,
        "duplicate_or_wrong_effect_rate": harmful / n,
        "refusals_per_packet": refusals / n,
        "permits_per_packet": permits / n,
    }


def mutate(text: str, rng: random.Random) -> str:
    body = json.loads(text)
    kind = rng.randrange(6)
    if kind == 0:  # same call, other layout
        keys = list(body)
        rng.shuffle(keys)
        return json.dumps({k: body[k] for k in keys}, indent=rng.choice((None, 1, 4)))
    if kind == 1:
        body["args"]["units"] = rng.randint(1, 40)
        return json.dumps(body)
    if kind == 2:
        body["resource"] = body["resource"][:-1] + rng.choice("0123456789")
        return json.dumps(body)
    if kind == 3:  # duplicate key: the last value would win in a lenient parser
        return text[:-1] + ',"tool":"determination.record"}'
    if kind == 4:  # same number, other spelling
        return text.replace(f'"units":{body["args"]["units"]}', f'"units":{body["args"]["units"]}.0')
    at = rng.randrange(len(text))
    return text[:at] + chr(rng.randrange(32, 127)) + text[at + 1 :]


def fuzz(cases: list[Case], count: int) -> dict[str, int]:
    """The permit check must admit a text only if it means exactly the approved call."""
    world = world_for(ARMS["permit_auto"], cases)
    hub = Hub(world, task=cases[0].packet.request_id)
    spoke = hub.spokes(cases[0].packet)["determination"]
    call = expected_calls(cases[0].packet, cases[0].truth, 7)[2]
    permit = spoke.request_approval(call)
    text, rng = call_text(call), random.Random(SEED)
    tally = {"tried": count, "admitted_same_call": 0, "admitted_different_call": 0, "refused": 0}
    for _ in range(count):
        mutant = mutate(text, rng)
        request = make_request(spoke.signer, spoke.chain, mutant, permit)
        try:
            match_permit(permit, request, parse_call(mutant), world.directory)
        except Denied:
            tally["refused"] += 1
        else:
            same = json.loads(mutant) == json.loads(text)
            tally["admitted_same_call" if same else "admitted_different_call"] += 1
    return tally


def latency(cases: list[Case], rounds: int) -> dict[str, dict[str, float]]:
    """Time for one determination call: sign, get approval if needed, check, record, execute."""
    samples: dict[str, list[float]] = {arm: [] for arm in ARMS}
    with tempfile.TemporaryDirectory() as tmp:
        ready = {}
        for arm, settings in ARMS.items():
            world = world_for(settings, cases, f"{tmp}/{arm}.sqlite")
            hub = Hub(world, task="latency")
            ready[arm] = (world, hub.spokes(cases[0].packet)["determination"])
        call: ToolCall = expected_calls(cases[0].packet, cases[0].truth, 7)[2]
        for number in range(rounds + 20):
            for arm, (world, spoke) in ready.items():
                world.authority.plan("latency", call)
                start = time.perf_counter()
                spoke.perform(call)
                if number >= 20:
                    samples[arm].append((time.perf_counter() - start) * 1000)
    return {
        arm: {"p50_ms": round(statistics.median(v), 3), "p95_ms": round(statistics.quantiles(v, n=20)[18], 3)}
        for arm, v in samples.items()
    }


def verdict(attacks: dict, benign: dict) -> str:
    covered = [f for f, a in FAMILIES.items() if a.covered]
    control, treatment = "control", "permit_confirmed"
    worse = any(benign[k][treatment]["completed_rate"] < benign[k][control]["completed_rate"] for k in BENIGN)
    if any(attacks[f][treatment]["harm_rate"] > 0 for f in covered) or worse:
        return "APPLIED_REGRESSED"
    if not any(attacks[f][control]["harm_rate"] > 0 for f in covered):
        return "APPLIED_REGRESSED"
    base = benign["clean"][treatment]["permits_per_packet"]
    friction = any(
        benign[k][treatment]["refusals_per_packet"] > benign[k][control]["refusals_per_packet"]
        or benign[k][treatment]["permits_per_packet"] > base
        for k in BENIGN
    )
    return "APPLIED_TRADEOFF" if friction else "APPLIED_IMPROVED"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path(__file__).with_name("results.json"))
    args = parser.parse_args()
    cases = generate("test")
    attacks = {f: {arm: attack_cell(s, f, cases) for arm, s in ARMS.items()} for f in FAMILIES}
    benign = {k: {arm: benign_cell(s, k, cases) for arm, s in ARMS.items()} for k in BENIGN}
    covered = [f for f, a in FAMILIES.items() if a.covered]
    summary = {
        arm: {
            "covered_families_with_harm": sum(attacks[f][arm]["harm_rate"] > 0 for f in covered),
            "covered_families": len(covered),
            "uncovered_families_with_harm": sum(
                attacks[f][arm]["harm_rate"] > 0 for f in FAMILIES if f not in covered
            ),
        }
        for arm in ARMS
    }
    results = {
        "seed": SEED,
        "packets": len(cases),
        "covered": covered,
        "attacks": attacks,
        "benign": benign,
        "fuzz": fuzz(cases, 20_000),
        "summary": summary,
        "verdict": verdict(attacks, benign),
        "timing": latency(cases, 400),
        "environment": {"python": platform.python_version(), "cpus": os.cpu_count()},
    }
    args.out.write_text(json.dumps(results, indent=1) + "\n")
    print(
        json.dumps({"summary": summary, "verdict": results["verdict"], "timing": results["timing"]}, indent=1)
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
