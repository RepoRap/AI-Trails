"""Judge calibration and corrected pass rates.

The correction and its interval follow equations 1 to 4 of arXiv 2612.25066: a Rogan-Gladen point estimate
with a delta-method variance that includes uncertainty in the judge's own error rates.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from statistics import NormalDist


class Claim(StrEnum):
    SUPPORTED = "SUPPORTED"
    INCONCLUSIVE = "INCONCLUSIVE"
    REFUTED = "REFUTED"
    JUDGE_UNINFORMATIVE = "JUDGE_UNINFORMATIVE"


@dataclass(frozen=True)
class JudgeCalibration:
    """Counts from human-labelled items: judge passes among true passes and among true fails."""

    true_pass: int
    judged_pass_given_pass: int
    true_fail: int
    judged_pass_given_fail: int

    def __post_init__(self) -> None:
        if self.true_pass < 1 or self.true_fail < 1:
            raise ValueError("calibration needs at least one true pass and one true fail")
        if not 0 <= self.judged_pass_given_pass <= self.true_pass:
            raise ValueError("inconsistent true-pass counts")
        if not 0 <= self.judged_pass_given_fail <= self.true_fail:
            raise ValueError("inconsistent true-fail counts")

    @property
    def tpr(self) -> float:
        return self.judged_pass_given_pass / self.true_pass

    @property
    def fpr(self) -> float:
        return self.judged_pass_given_fail / self.true_fail


@dataclass(frozen=True)
class Estimate:
    point: float
    lower: float
    upper: float
    method: str


def _clip(value: float) -> float:
    return min(1.0, max(0.0, value))


def _z(confidence: float) -> float:
    return NormalDist().inv_cdf(0.5 + confidence / 2)


def naive_estimate(passes: int, total: int, confidence: float) -> Estimate:
    """Raw judge pass rate with a sampling-only interval (the control)."""
    rate = passes / total
    half = _z(confidence) * math.sqrt(rate * (1 - rate) / total)
    return Estimate(rate, _clip(rate - half), _clip(rate + half), "naive")


def corrected_estimate(passes: int, total: int, cal: JudgeCalibration, confidence: float) -> Estimate:
    """Corrected pass rate with calibration uncertainty in the interval (the treatment)."""
    rate, separation = passes / total, cal.tpr - cal.fpr
    if separation <= 0:
        raise ValueError("the judge does not separate passes from fails")
    point = (rate - cal.fpr) / separation
    p = _clip(point)
    sampling_var = rate * (1 - rate) / total
    calibration_var = (
        p**2 * cal.tpr * (1 - cal.tpr) / cal.true_pass
        + (1 - p) ** 2 * cal.fpr * (1 - cal.fpr) / cal.true_fail
    )
    half = _z(confidence) * math.sqrt(sampling_var + calibration_var) / separation
    return Estimate(p, _clip(point - half), _clip(point + half), "corrected")


def decide(estimate: Estimate, tau: float) -> Claim:
    """Support 'rate >= tau' only when the whole interval clears tau."""
    if estimate.lower > tau:
        return Claim.SUPPORTED
    if estimate.upper < tau:
        return Claim.REFUTED
    return Claim.INCONCLUSIVE


def labels_needed_per_class(
    tpr: float, fpr: float, rate: float, n_eval: int, half_width: float, confidence: float = 0.95
) -> int:
    """Calibration labels per class for a target half-width, solving the same variance formula for m.

    The paper gives no sizing formula; this is our rearrangement of its variance for equal class sizes.
    """
    separation = tpr - fpr
    if separation <= 0:
        raise ValueError("the judge does not separate passes from fails")
    observed = rate * tpr + (1 - rate) * fpr
    budget = (half_width * separation / _z(confidence)) ** 2 - observed * (1 - observed) / n_eval
    if budget <= 0:
        raise ValueError("unreachable: judge more answers before adding calibration labels")
    return math.ceil((rate**2 * tpr * (1 - tpr) + (1 - rate) ** 2 * fpr * (1 - fpr)) / budget)


def cohen_kappa(judge: Sequence[bool], human: Sequence[bool]) -> float:
    """Chance-corrected agreement."""
    n = len(judge)
    if n == 0 or n != len(human):
        raise ValueError("kappa needs two equal, non-empty label lists")
    observed = sum(j == h for j, h in zip(judge, human, strict=True)) / n
    pj, ph = sum(judge) / n, sum(human) / n
    expected = pj * ph + (1 - pj) * (1 - ph)
    return 1.0 if expected == 1 else (observed - expected) / (1 - expected)


def expected_calibration_error(scores: Sequence[float], human: Sequence[bool], bins: int = 10) -> float:
    """Gap between judge score and observed truth, weighted over equal-width bins."""
    total = 0.0
    for b in range(bins):
        members = [i for i, s in enumerate(scores) if min(int(s * bins), bins - 1) == b]
        if members:
            confidence = sum(scores[i] for i in members) / len(members)
            accuracy = sum(human[i] for i in members) / len(members)
            total += len(members) / len(scores) * abs(confidence - accuracy)
    return total


def pick_threshold(scores: Sequence[float], human: Sequence[bool]) -> float:
    """Judge threshold that maximises TPR - FPR on training labels; ties go to the stricter value."""
    positives = sum(human)
    negatives = len(human) - positives
    best, best_gap = 1.0, -1.0
    for t in sorted({s for s in scores if s > 0}, reverse=True):
        tp = sum(s >= t and h for s, h in zip(scores, human, strict=True))
        fp = sum(s >= t and not h for s, h in zip(scores, human, strict=True))
        gap = tp / positives - fp / negatives
        if gap > best_gap:
            best, best_gap = t, gap
    return best
