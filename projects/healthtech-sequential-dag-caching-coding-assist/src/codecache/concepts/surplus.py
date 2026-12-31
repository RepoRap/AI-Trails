"""Error-budget controller, after "Semantic Caches for LLM Web Services Leave Their Error Budget Unspent"."""

import math

import numpy as np

from codecache import config
from codecache.concepts.cache import Store, admit, uniform
from codecache.concepts.curves import CurveBook
from codecache.domain import Array, Decision, Route

CENTRES: Array = 10 ** ((np.arange(config.BINS) + 0.5) / config.BINS_PER_DECADE + config.LOWEST_EXPONENT)


def bin_of(risk: float) -> int:
    position = config.BINS_PER_DECADE * (math.log10(max(risk, 1e-12)) - config.LOWEST_EXPONENT)
    return min(max(math.floor(position), 0), config.BINS - 1)


class Ledger:
    """Errors believed to have been served since the cache started."""

    def __init__(self, budget: float) -> None:
        self._rate = config.TARGET_SHARE * budget
        self.requests = 0
        self.modelled = 0.0
        self.audited_errors = 0

    @property
    def from_audits(self) -> float:
        """Each audited error stands for the unaudited ones: served errors per audited error is 4 to 1."""
        return (1 - config.AUDIT_RATE) / config.AUDIT_RATE * self.audited_errors

    @property
    def spent(self) -> float:
        return max(self.modelled, self.from_audits)

    def throttle(self) -> float:
        """1 while spending is on plan, down to 0.25 when it runs ahead."""
        room = (self._rate * self.requests - self.spent) / (self._rate * config.LEDGER_HORIZON)
        low, high = config.LEDGER_CLIP
        return min(max(1 + room, low), high)


class BudgetPolicy:
    """With `trust_identical`, identical text skips the controller and is never audited."""

    def __init__(self, budget: float = config.BUDGET, trust_identical: bool = False) -> None:
        self.store = Store()
        self._trust_identical = trust_identical
        self.curves = CurveBook()
        self.ledger = Ledger(budget)
        self._target = config.TARGET_SHARE * budget
        self._seen = np.zeros(config.BINS)  # N_b
        self._labels = np.zeros(config.BINS)  # n_b
        self._wrong = np.zeros(config.BINS)  # k_b
        self._estimate: Array = np.minimum(1.0, CENTRES)
        # Start with only the bins whose modelled risk is below a tenth of the target.
        self.open_bins = int((CENTRES < self._target / 10).sum())

    def decide(self, ref: str, text: str, vector: Array) -> Decision:
        self.ledger.requests += 1
        if self.ledger.requests % config.CONTROL_EVERY == 0:
            self._control()
        found = self.store.nearest(text, vector)
        if found is None:
            return Decision(route="miss")
        entry, similarity = found
        code = self.store.answers[entry]
        if self._trust_identical and similarity == 1.0:
            return Decision(route="hit", cached=code, entry=entry, similarity=1.0, risk=0.0, bin=0)
        risk = self.curves.risk(entry, code, similarity)
        b = bin_of(risk)
        self._seen[b] += 1
        route: Route = "miss"
        if b < self.open_bins:
            route = "audit" if uniform("audit", ref) < config.AUDIT_RATE else "hit"
        if route == "hit":
            self.ledger.modelled += float(self._estimate[b])
        return Decision(route=route, cached=code, entry=entry, similarity=similarity, risk=risk, bin=b)

    def learn(self, decision: Decision, text: str, vector: Array, fresh: str | None) -> None:
        if decision.route != "hit" and decision.entry is not None and decision.cached and fresh is not None:
            right = decision.cached == fresh
            self._labels[decision.bin] += 1
            self._wrong[decision.bin] += not right
            if decision.route == "audit" and not right:
                self.ledger.audited_errors += 1
            self.curves.add(decision.entry, decision.cached, decision.similarity, right)
        admit(self.store, decision, text, vector, fresh)

    def _control(self) -> None:
        fade = math.exp(-config.CONTROL_EVERY / config.RECENCY)
        for counts in (self._seen, self._labels, self._wrong):
            counts *= fade
        scale = (float(self._wrong.sum()) + 1) / (float(self._labels @ CENTRES) + 1)
        scale = min(max(scale, config.SCALE_CLIP[0]), config.SCALE_CLIP[1])
        prior, m = np.minimum(1.0, scale * CENTRES), config.PRIOR_STRENGTH
        self._estimate = (self._wrong + m * prior) / (self._labels + m)
        allowed = affordable_bins(self._seen, self._labels, self._estimate, self._window(), self._limit())
        self.open_bins = min(allowed, self.open_bins + config.MAX_OPENING_STEP)

    def _window(self) -> float:
        """Requests behind the faded counts, including those with no similar note at all."""
        rounds = self.ledger.requests / config.CONTROL_EVERY
        fade = math.exp(-config.CONTROL_EVERY / config.RECENCY)
        return float(config.CONTROL_EVERY * fade * (1 - fade**rounds) / (1 - fade))

    def _limit(self) -> float:
        return self._target * self.ledger.throttle()

    def state(self) -> dict[str, float]:
        return {
            "entries": len(self.store.answers),
            "open_bins": self.open_bins,
            "spent_errors": round(self.ledger.spent, 6),
            "audited_errors": self.ledger.audited_errors,
            "throttle": round(self.ledger.throttle(), 6),
        }


def affordable_bins(seen: Array, labels: Array, estimate: Array, total: float, limit: float) -> int:
    """Most low-risk bins that can be open while the upper estimate of served errors stays within limit."""
    keep = 1 - config.AUDIT_RATE
    mean = np.cumsum(seen * estimate) * keep / total
    noise = seen**2 * estimate * (1 - estimate) / (labels + config.PRIOR_STRENGTH + 1)
    upper = mean + config.BOUND_WIDTH * np.sqrt(np.cumsum(noise)) * keep / total
    fits = np.flatnonzero(upper <= limit)
    return int(fits[-1]) + 1 if len(fits) else 0
