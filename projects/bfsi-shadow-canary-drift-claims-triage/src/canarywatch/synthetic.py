"""Seeded synthetic claims and the shifts applied to them. Fraud labels never leave this module's users:
the benchmark and the training step."""

from dataclasses import dataclass

import numpy as np

from canarywatch.config import SEED
from canarywatch.domain import FEATURES, Array, Claim

SPLITS = {"train": 1, "calibration": 2, "validation": 3, "test": 4}
FRAUD_RATE = 0.12
RING_SHARE = 0.12
RAMP_CLAIMS = 600
SILENT_OFFSET = -0.7
SHIFTS = ("ring", "template", "silent_update", "ramp", "spread", "seasonal")
COVERED = ("ring", "template", "silent_update", "ramp")
COL = {name: i for i, name in enumerate(FEATURES)}


@dataclass(frozen=True)
class Batch:
    split: str
    stream: int
    features: Array
    fraud: Array
    candidate_offset: Array

    def claim(self, i: int) -> Claim:
        tag = f"{self.split}-{self.stream}-{i}"
        return Claim(
            claim_number=f"CLM-{tag}",
            policy_number=f"POL-{tag}",
            claimant=f"Synthetic Claimant {tag}",
            features=tuple(float(v) for v in self.features[i]),
        )

    def claim_numbers(self) -> list[str]:
        return [f"CLM-{self.split}-{self.stream}-{i}" for i in range(len(self.features))]


def generate(split: str, stream: int, n: int, shift: str | None = None, change_at: int = 0) -> Batch:
    if shift is not None and shift not in SHIFTS:
        raise ValueError(f"unknown shift: {shift}")
    rng = np.random.default_rng([SEED, SPLITS[split], stream])
    fraud = (rng.random(n) < FRAUD_RATE).astype(np.float64)
    normal = rng.standard_normal((n, len(FEATURES)))
    uniform = rng.random((n, 4))
    after = np.arange(n) >= change_at if shift else np.zeros(n, dtype=bool)

    member = np.zeros(n, dtype=bool)
    if shift == "ring":
        member = after & (uniform[:, 0] < RING_SHARE)
    elif shift == "ramp":
        growth = np.clip((np.arange(n) - change_at + 1) / RAMP_CLAIMS, 0, 1)
        member = after & (uniform[:, 0] < 2 * RING_SHARE * growth)
    fraud = np.where(member, 1.0, fraud)
    # A ring files fraud that looks ordinary, except that every car goes to the same nearby garage.
    visible = np.where(member, 0.0, fraud)

    x = np.empty_like(normal)
    x[:, COL["amount_ratio"]] = np.exp(-1.2 + 0.6 * visible + 0.5 * normal[:, 0])
    x[:, COL["policy_age"]] = np.exp(1.5 - 0.7 * visible + 0.7 * normal[:, 1])
    x[:, COL["report_delay"]] = np.exp(1.0 + 0.7 * visible + 0.6 * normal[:, 2])
    x[:, COL["prior_claims"]] = np.floor(np.exp(0.1 + 0.6 * visible + 0.7 * normal[:, 3]))
    x[:, COL["garage_distance"]] = np.exp(np.where(member, 0.2, 2.0) + 0.6 * normal[:, 4])
    x[:, COL["photo_count"]] = np.floor(np.exp(1.6 - 0.4 * visible + 0.4 * normal[:, 5]))
    x[:, COL["note_length"]] = 60 + 15 * normal[:, 6]
    x[:, COL["estimate_gap"]] = 0.10 + 0.15 * visible + 0.12 * normal[:, 7]
    x[:, COL["night_incident"]] = uniform[:, 1] < 0.20
    x[:, COL["injury"]] = uniform[:, 2] < 0.10 + 0.15 * visible

    if shift == "template":
        x[after, COL["note_length"]] += 5
        x[after, COL["photo_count"]] = np.floor(x[after, COL["photo_count"]] * 1.2)
        x[after, COL["report_delay"]] *= 1.2
        x[after, COL["estimate_gap"]] += 0.04
        x[after, COL["amount_ratio"]] *= 1.15
    elif shift == "spread":
        x[after, COL["note_length"]] = 60 + 1.8 * (x[after, COL["note_length"]] - 60)
    elif shift == "seasonal":
        x[after, COL["night_incident"]] = uniform[after, 1] < 0.40
    offset = np.where(after & (shift == "silent_update"), SILENT_OFFSET, 0.0)
    return Batch(split, stream, np.round(x, 4), fraud, offset)
