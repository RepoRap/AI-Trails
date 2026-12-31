"""Seeded note generator. All names, numbers and notes are invented."""

from dataclasses import dataclass

import numpy as np

from codecache import config
from codecache.catalogue import (
    COMPLICATION,
    CONTROL,
    DISEASE,
    INJURY,
    SIDE,
    SITE,
    VISIT,
    all_codes,
)
from codecache.domain import Request

SPLITS = {"train": 1, "validation": 2, "test": 3}
COVERED = ("steady", "lookalike_shift")
SCENARIOS = (*COVERED, "varied_wording", "silent_update")
HABIT = 0.6  # share of phrases written in the usual wording
FIRST = ("Asha", "Ravi", "Meera", "John", "Fatima", "Chen", "Olga", "Samuel", "Lucia", "Tomas")
LAST = ("Varkey", "Iyer", "Okafor", "Novak", "Haddad", "Silva", "Brandt", "Kowal", "Quispe", "Moreau")
OPENERS = ("", "assessment:", "dx:", "impression:", "please code:", "seen in clinic for", "known case of")
CLOSERS = ("", "plan discussed", "review in two weeks", "advised rest", "meds continued", "bloods sent")


@dataclass(frozen=True)
class Stream:
    requests: list[Request]
    codes: list[str]  # the true code of each note
    family: list[str]


def _pick(rng: np.random.Generator, options: tuple[str, ...]) -> str:
    return options[int(rng.integers(len(options)))]


def _usual(rng: np.random.Generator, options: tuple[str, ...], habit: float) -> str:
    """Writers have habits: the first wording is used most of the time."""
    return options[0] if rng.random() < habit else _pick(rng, options)


def describe(code: str, rng: np.random.Generator, habit: float = HABIT) -> str:
    """One way of writing the condition behind a code."""
    head, tail = code.removeprefix("SX-").split(".")
    if len(head) == 4:
        side = _usual(rng, SIDE[tail[0]], habit) if SIDE[tail[0]] else ""
        site, injury = _usual(rng, SITE[head[2:]], habit), _usual(rng, INJURY[head[:2]], habit)
        core = f"{side} {site} {injury}" if rng.random() < 0.6 else f"{injury} of {side} {site}"
        extra = _usual(rng, VISIT[tail[1]], habit)
        text = f"{core}, {extra}" if rng.random() < 0.7 else f"{extra}, {core}"
    else:
        parts = [
            _usual(rng, DISEASE[head], habit),
            _usual(rng, COMPLICATION[tail[0]], habit),
            _usual(rng, CONTROL[tail[1]], habit),
        ]
        if rng.random() < 0.3:
            parts = [parts[0], parts[2], parts[1]]
        text = f"{parts[0]} {parts[1]}, {parts[2]}"
    return " ".join(text.split())


def _identifiers(name: str, rng: np.random.Generator) -> str:
    kind = int(rng.integers(6))
    number = int(rng.integers(10_000_000, 99_999_999))
    day = f"{rng.integers(1, 28):02d}/{rng.integers(1, 12):02d}/{rng.integers(1940, 2015)}"
    return (
        "",
        f"pt {name}",
        f"{name}, MRN {number}",
        f"{name} DOB {day}",
        f"MRN: {number} DOB {day}",
        f"{name}, tel 555-01{rng.integers(10, 99)}-{rng.integers(1000, 9999)}",
    )[kind]


def _popularity(count: int, rng: np.random.Generator) -> np.ndarray:
    weights = 1.0 / np.arange(1, count + 1) ** 1.0
    return np.asarray(rng.permutation(weights / weights.sum()))


def generate(split: str, stream: int, notes: int, scenario: str = "steady", change_at: int = 3000) -> Stream:
    if scenario not in SCENARIOS:
        raise ValueError(f"unknown scenario {scenario}")
    rng = np.random.default_rng([config.SEED, SPLITS[split], stream])
    injuries, chronic = all_codes()
    popular = _popularity(len(injuries), rng), _popularity(len(chronic), rng)
    habit = 0.0 if scenario == "varied_wording" else HABIT
    requests, codes, families = [], [], []
    for i in range(notes):
        shifted = scenario == "lookalike_shift" and i >= change_at
        is_chronic = rng.random() < (0.85 if shifted else 0.30)
        pool, weights = (chronic, popular[1]) if is_chronic else (injuries, popular[0])
        code = pool[int(rng.choice(len(pool), p=weights))]
        name = f"{_pick(rng, FIRST)} {_pick(rng, LAST)}"
        parts = [
            _identifiers(name, rng),
            _usual(rng, OPENERS, habit),
            describe(code, rng, habit),
            _usual(rng, CLOSERS, habit),
        ]
        note = " ".join(p for p in parts if p)
        if rng.random() < 0.2:
            note = note.upper()
        requests.append(
            Request(request_id=f"{split}-{stream}-{i:05d}", hospital="north", patient_name=name, note=note)
        )
        codes.append(code)
        families.append("chronic" if is_chronic else "injury")
    return Stream(requests, codes, families)
