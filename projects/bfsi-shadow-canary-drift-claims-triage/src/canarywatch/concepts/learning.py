"""Ridge logistic regression and the search for where a shift may have started."""

from dataclasses import dataclass

import numpy as np

from canarywatch.domain import Array


def sigmoid(x: Array) -> Array:
    clipped: Array = np.clip(x, -30.0, 30.0)
    out: Array = 1.0 / (1.0 + np.exp(-clipped))
    return out


def fit_logistic(x: Array, y: Array, ridge: float, balanced: bool = False, steps: int = 8) -> Array:
    """Newton's method. Returns coefficients with the intercept last, which is not penalised."""
    design = np.column_stack([x, np.ones(len(x))])
    weight = np.ones(len(x))
    if balanced:
        share = y.mean()
        weight = np.where(y == 1, 0.5 / share, 0.5 / (1 - share))
    penalty = np.full(design.shape[1], ridge)
    penalty[-1] = 1e-6
    beta: Array = np.zeros(design.shape[1])
    for _ in range(steps):
        p = sigmoid(design @ beta)
        gradient = design.T @ (weight * (y - p)) - penalty * beta
        curvature = (design * (weight * p * (1 - p))[:, None]).T @ design + np.diag(penalty)
        beta = beta + np.linalg.solve(curvature, gradient)
    # Rounding removes last-digit differences between processors.
    rounded: Array = np.round(beta, 6)
    return rounded


@dataclass(frozen=True)
class Split:
    start: int
    columns: tuple[int, ...]


def locate_shift(history: Array, max_columns: int, min_segment: int) -> Split:
    """Most likely start of a mean shift, looking at up to `max_columns` columns.

    Score of a start: scaled squared gap between the means before and after, summed over the
    best columns, less a penalty for each column used.
    """
    n, d = history.shape
    starts = np.arange(min_segment, n - min_segment + 1)
    before = np.cumsum(history, axis=0)[starts - 1]
    total = history.sum(axis=0)
    after_n = (n - starts)[:, None]
    gap = (total - before) / after_n - before / starts[:, None]
    scaled = gap**2 * (starts[:, None] * after_n / n)
    order = np.argsort(-scaled, axis=1, kind="stable")[:, :max_columns]
    gains = np.cumsum(np.take_along_axis(scaled, order, axis=1) - 2 * np.log(d), axis=1)
    best = int(np.argmax(np.round(gains.max(axis=1), 8)))
    used = int(np.argmax(np.round(gains[best], 8))) + 1
    return Split(int(starts[best]), tuple(sorted(int(c) for c in order[best, :used])))


@dataclass(frozen=True)
class Witness:
    """Scores how much a claim looks like it came after the shift, from 0 to 1."""

    columns: tuple[int, ...]
    beta: Array

    def __call__(self, rows: Array) -> Array:
        return sigmoid(rows[..., list(self.columns)] @ self.beta[:-1] + self.beta[-1])


def learn_witness(history: Array, max_columns: int, min_segment: int, ridge: float) -> Witness:
    split = locate_shift(history, max_columns, min_segment)
    after = (np.arange(len(history)) >= split.start).astype(np.float64)
    beta = fit_logistic(history[:, list(split.columns)], after, ridge, balanced=True)
    return Witness(split.columns, beta)
