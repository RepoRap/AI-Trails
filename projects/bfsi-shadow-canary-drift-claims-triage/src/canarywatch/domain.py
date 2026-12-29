"""Claims, decisions and the fixed column order that every monitor sees."""

import hashlib
import hmac
from typing import Literal

import numpy as np
from numpy.typing import NDArray
from pydantic import BaseModel, ConfigDict, Field, FiniteFloat

Array = NDArray[np.float64]
Route = Literal["fast_track", "investigate"]
Server = Literal["incumbent", "candidate"]

FEATURES = (
    "amount_ratio",
    "policy_age",
    "report_delay",
    "prior_claims",
    "garage_distance",
    "photo_count",
    "note_length",
    "estimate_gap",
    "night_incident",
    "injury",
)
SCORES = ("incumbent_score", "candidate_score")
COLUMNS = FEATURES + SCORES
FEATURE_VERSION = hashlib.sha256("|".join(COLUMNS).encode()).hexdigest()[:16]


class Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Claim(Frozen):
    """One claim. Names and numbers are needed to serve it but must never be logged."""

    claim_number: str = Field(min_length=1, max_length=64)
    policy_number: str = Field(min_length=1, max_length=64)
    claimant: str = Field(min_length=1, max_length=120)
    features: tuple[FiniteFloat, ...] = Field(min_length=len(FEATURES), max_length=len(FEATURES))


class Decision(Frozen):
    ref: str
    route: Route
    served_by: Server
    state: Literal["canary", "rolled_back"]
    evidence: float


def claim_ref(key: bytes, claim_number: str) -> str:
    """Keyed one-way reference, so logs can be joined without holding the claim number."""
    return hmac.new(key, claim_number.encode(), hashlib.sha256).hexdigest()[:24]


def array_digest(values: Array) -> str:
    fixed = np.round(np.asarray(values, dtype="<f8"), 6) + 0.0  # + 0.0 turns -0.0 into 0.0
    return hashlib.sha256(str(fixed.shape).encode() + fixed.tobytes()).hexdigest()
