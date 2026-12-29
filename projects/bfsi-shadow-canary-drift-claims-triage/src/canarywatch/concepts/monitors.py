"""The drift monitors. All of them read one standardised row per claim and latch on alarm."""

import math
from typing import Protocol

import numpy as np

from canarywatch import config
from canarywatch.concepts.learning import Witness, learn_witness
from canarywatch.domain import Array


class Monitor(Protocol):
    alarmed: bool

    def observe(self, row: Array) -> bool: ...

    @property
    def evidence(self) -> float: ...

    def suspects(self) -> tuple[int, ...]: ...


class BettingMonitor:
    """Shiryaev-Roberts e-detector with a learned, predictable payoff (arXiv 2610.17399)."""

    def __init__(self, calibration: Array, target_run_length: float = config.TARGET_RUN_LENGTH) -> None:
        if len(calibration) < 2:
            raise ValueError("calibration needs at least two claims")
        self._calibration = calibration
        self._target = target_run_length
        self._history = np.empty((config.HISTORY, calibration.shape[1]))
        self._seen = 0
        self._evidence = 0.0
        self.witness: Witness | None = None
        self.null_mean = 0.0
        self.alarmed = False

    @property
    def evidence(self) -> float:
        return self._evidence

    def suspects(self) -> tuple[int, ...]:
        return self.witness.columns if self.witness else ()

    def observe(self, row: Array) -> bool:
        if self.alarmed:
            return True
        self._bet(row)
        self._learn(row)
        self.alarmed = self._evidence >= self._target
        return self.alarmed

    def _bet(self, row: Array) -> None:
        if self.witness is None:
            return
        payoff = float(self.witness(row)) - self.null_mean
        self._evidence = (1.0 + self._evidence) * (1.0 + config.BET * payoff)

    def _learn(self, row: Array) -> None:
        self._history[self._seen % config.HISTORY] = row
        self._seen += 1
        if self._seen < config.BURN_IN or self._seen % config.REFIT_EVERY:
            return
        self.witness = learn_witness(
            self._ordered_history(), config.MAX_COLUMNS, config.MIN_SEGMENT, config.RIDGE
        )
        self.null_mean = float(self.witness(self._calibration).mean())

    def _ordered_history(self) -> Array:
        if self._seen <= config.HISTORY:
            return self._history[: self._seen]
        return np.roll(self._history, -(self._seen % config.HISTORY), axis=0)


class WindowedMonitor:
    """Compares the last `WINDOW` claims with the calibration claims, every `CHECK_EVERY` claims."""

    def __init__(self, calibration: Array, limit: float) -> None:
        self._calibration = np.sort(calibration, axis=0)
        self._limit = limit
        self._window = np.empty((config.WINDOW, calibration.shape[1]))
        self._seen = 0
        self._latest: Array = np.zeros(calibration.shape[1])
        self.alarmed = False

    @property
    def evidence(self) -> float:
        return float(self._latest.max())

    def suspects(self) -> tuple[int, ...]:
        return tuple(int(c) for c in np.flatnonzero(self._latest > self._limit))

    def observe(self, row: Array) -> bool:
        if self.alarmed:
            return True
        self._window[self._seen % config.WINDOW] = row
        self._seen += 1
        if self._seen >= config.WINDOW and self._seen % config.CHECK_EVERY == 0:
            self._latest = self.distances()
            self.alarmed = self.evidence > self._limit
        return self.alarmed

    def distances(self) -> Array:
        raise TypeError("use KSMonitor or PSIMonitor")


def ks_limit(level: float, columns: int) -> float:
    """Large-sample cut-off for the scaled KS distance, with the level split across columns."""
    corrected = level / columns
    return math.sqrt(-math.log(corrected / 2) / 2)


class KSMonitor(WindowedMonitor):
    def __init__(self, calibration: Array, limit: float | None = None) -> None:
        default = ks_limit(config.KS_LEVEL, calibration.shape[1])
        super().__init__(calibration, default if limit is None else limit)

    def distances(self) -> Array:
        reference, window = self._calibration, np.sort(self._window, axis=0)
        n, m = len(window), len(reference)
        out = np.empty(reference.shape[1])
        for c in range(reference.shape[1]):
            points = np.concatenate([reference[:, c], window[:, c]])
            below_ref = np.searchsorted(reference[:, c], points, side="right") / m
            below_win = np.searchsorted(window[:, c], points, side="right") / n
            out[c] = np.abs(below_ref - below_win).max()
        scaled: Array = out * math.sqrt(n * m / (n + m))
        return scaled


class PSIMonitor(WindowedMonitor):
    def __init__(self, calibration: Array, limit: float = config.PSI_LIMIT) -> None:
        super().__init__(calibration, limit)
        quantiles = np.linspace(0, 1, config.PSI_BINS + 1)[1:-1]
        self._edges = [np.unique(np.quantile(column, quantiles)) for column in calibration.T]
        self._expected = [self._shares(calibration[:, c], c) for c in range(calibration.shape[1])]

    def _shares(self, values: Array, column: int) -> Array:
        edges = self._edges[column]
        counts = np.bincount(np.searchsorted(edges, values, side="left"), minlength=len(edges) + 1)
        return np.asarray((counts + 0.5) / (len(values) + 0.5 * (len(edges) + 1)), dtype=np.float64)

    def distances(self) -> Array:
        out = np.empty(len(self._edges))
        for c, expected in enumerate(self._expected):
            actual = self._shares(self._window[:, c], c)
            out[c] = float(np.sum((actual - expected) * np.log(actual / expected)))
        return out
