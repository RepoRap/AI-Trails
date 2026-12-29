"""The two triage models. `FaultyScorer` stands in for a vendor model that fails or changes."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

import numpy as np

from canarywatch.concepts.learning import fit_logistic
from canarywatch.domain import FEATURES, Array

# Skewed columns are logged before standardising, for the models and the monitors alike.
LOGGED = tuple(
    FEATURES.index(n)
    for n in ("amount_ratio", "policy_age", "report_delay", "prior_claims", "garage_distance", "photo_count")
)


class ScorerError(RuntimeError):
    """The model did not return a score."""


class Scorer(Protocol):
    def score(self, features: Array) -> Array: ...


def transform(features: Array) -> Array:
    out: Array = np.array(features, dtype=np.float64)
    out[..., LOGGED] = np.log(np.maximum(out[..., LOGGED], 0.0) + 0.1)
    return out


@dataclass(frozen=True)
class LogisticScorer:
    columns: tuple[int, ...]
    mean: Array
    scale: Array
    beta: Array

    @classmethod
    def train(cls, features: Array, fraud: Array, names: tuple[str, ...]) -> "LogisticScorer":
        columns = tuple(FEATURES.index(n) for n in names)
        x = transform(features)[:, columns]
        mean, scale = x.mean(axis=0), x.std(axis=0)
        return cls(columns, mean, scale, fit_logistic((x - mean) / scale, fraud, ridge=1.0))

    def score(self, features: Array) -> Array:
        """Log-odds of fraud."""
        x = (transform(features)[..., self.columns] - self.mean) / self.scale
        out: Array = np.round(x @ self.beta[:-1] + self.beta[-1], 4)
        return out


class FaultyScorer:
    """Wraps a scorer. `fault` gets the call number and returns an offset, or None to fail."""

    def __init__(self, inner: Scorer, fault: Callable[[int], float | None]) -> None:
        self._inner = inner
        self._fault = fault
        self._calls = 0

    def score(self, features: Array) -> Array:
        offset = self._fault(self._calls)
        self._calls += 1
        if offset is None:
            raise ScorerError("candidate timed out")
        out: Array = np.round(self._inner.score(features) + offset, 4)
        return out
