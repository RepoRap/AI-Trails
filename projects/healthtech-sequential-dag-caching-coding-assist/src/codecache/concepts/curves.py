"""How likely a reused answer is to be wrong, as a function of similarity."""

import math

import numpy as np

from codecache import config
from codecache.domain import Array


class Curve:
    """Logistic curve for P(right | similarity), refitted only once its labels have grown by a tenth.

    Two made-up labels pin it down: similarity 0 is wrong and similarity 1 is right.
    """

    def __init__(self, keep: int, pessimism: float) -> None:
        self._keep, self._pessimism = keep, pessimism
        self._x: list[float] = [0.0, 1.0]
        self._y: list[float] = [0.0, 1.0]
        self.labels = 0
        self._fitted_at = -1
        self._beta: Array = np.zeros(2)
        self._cov: Array = np.eye(2)

    def add(self, similarity: float, right: bool) -> None:
        self._x.append(similarity)
        self._y.append(float(right))
        self.labels += 1
        if len(self._x) > self._keep + 2:
            del self._x[2], self._y[2]

    def _fit(self) -> None:
        x = np.column_stack([np.ones(len(self._x)), np.asarray(self._x) - 0.8])
        y, beta = np.asarray(self._y), np.zeros(2)
        ridge = np.diag([config.CURVE_RIDGE, config.CURVE_RIDGE / 25])
        hessian = np.eye(2)
        for _ in range(25):
            p = 1 / (1 + np.exp(-np.clip(x @ beta, -30, 30)))
            hessian = (x * (p * (1 - p))[:, None]).T @ x + ridge
            step = np.linalg.solve(hessian, x.T @ (y - p) - ridge @ beta)
            beta = beta + np.clip(step, -5, 5)
            if float(np.abs(step).max()) < 1e-6:
                break
        beta[1] = max(beta[1], 0.0)
        self._beta, self._cov, self._fitted_at = beta, np.linalg.inv(hessian), self.labels

    def risk(self, similarity: float) -> float:
        """Chance that the answer is wrong, raised by `pessimism` standard errors."""
        if self._fitted_at < 0 or self.labels > self._fitted_at * (1 + config.REFIT_GROWTH):
            self._fit()
        d = similarity - 0.8
        b, c = self._beta, self._cov
        spread = math.sqrt(max(float(c[0, 0] + 2 * d * c[0, 1] + d * d * c[1, 1]), 0.0))
        logit = float(b[0] + b[1] * d) - self._pessimism * spread
        return 1 / (1 + math.exp(max(-30.0, min(30.0, logit))))


class CurveBook:
    """Curves per stored note and per code, with pooled curves for notes that have little history."""

    def __init__(
        self, min_labels: int = config.MIN_CURVE_LABELS, pessimism: float = config.CURVE_PESSIMISM
    ) -> None:
        self._min_labels, self._pessimism = min_labels, pessimism
        self._entries: dict[int, Curve] = {}
        self._clusters: dict[str, Curve] = {}
        self._strata = [Curve(config.POOLED_LABELS, pessimism) for _ in range(3)]
        self._right: dict[int, int] = {}

    def _new(self) -> Curve:
        return Curve(config.CURVE_LABELS, self._pessimism)

    def _stratum(self, entry: int) -> int:
        right = self._right.get(entry, 0)
        return 0 if right == 0 else (1 if right <= 3 else 2)

    def add(self, entry: int, code: str, similarity: float, right: bool) -> None:
        self._entries.setdefault(entry, self._new()).add(similarity, right)
        self._clusters.setdefault(code, self._new()).add(similarity, right)
        self._strata[self._stratum(entry)].add(similarity, right)
        self._right[entry] = self._right.get(entry, 0) + int(right)

    def entry_risk(self, entry: int, similarity: float) -> float | None:
        curve = self._entries.get(entry)
        if curve is None or curve.labels < self._min_labels:
            return None
        return curve.risk(similarity)

    def risk(self, entry: int, code: str, similarity: float) -> float:
        """The lower of the note's and the code's risk; the pooled curve if neither has enough labels."""
        found = [
            c.risk(similarity)
            for c in (self._entries.get(entry), self._clusters.get(code))
            if c is not None and c.labels >= self._min_labels
        ]
        return min(found) if found else self._strata[self._stratum(entry)].risk(similarity)
