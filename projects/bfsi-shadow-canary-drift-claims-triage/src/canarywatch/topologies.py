"""Shadow scoring, the canary slice, automatic rollback and replay."""

import hashlib
import hmac
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache

import numpy as np

from canarywatch import config
from canarywatch.concepts.monitors import BettingMonitor, KSMonitor, Monitor
from canarywatch.domain import COLUMNS, Array, Claim, Decision, Server, array_digest, claim_ref
from canarywatch.providers import LogisticScorer, Scorer, ScorerError, transform
from canarywatch.synthetic import Batch, generate
from canarywatch.telemetry import Recorder, Step, TraceError, span
from canarywatch.tracking import Dataset, LineageTracker

DEMO_KEY = b"demo-key-not-for-production"


@dataclass(frozen=True)
class Baseline:
    """Everything fitted before monitoring starts. Scaling comes from training claims only."""

    incumbent: LogisticScorer
    candidate: LogisticScorer
    mean: Array
    scale: Array

    def rows(self, features: Array, incumbent: Array, candidate: Array) -> Array:
        """Standardised monitor input, one row per claim."""
        raw = np.concatenate([transform(features), incumbent[..., None], candidate[..., None]], axis=-1)
        out: Array = np.round((raw - self.mean) / self.scale, 6)
        return out

    def batch_rows(self, batch: Batch) -> Array:
        old = self.incumbent.score(batch.features)
        new = np.round(self.candidate.score(batch.features) + batch.candidate_offset, 4)
        return self.rows(batch.features, old, new)


@lru_cache(maxsize=1)
def fit_baseline() -> Baseline:
    batch = generate("train", 0, 6000)
    incumbent = LogisticScorer.train(
        batch.features, batch.fraud, ("amount_ratio", "policy_age", "prior_claims")
    )
    candidate = LogisticScorer.train(
        batch.features,
        batch.fraud,
        (
            "amount_ratio",
            "policy_age",
            "report_delay",
            "prior_claims",
            "photo_count",
            "estimate_gap",
            "injury",
        ),
    )
    raw = np.column_stack(
        [transform(batch.features), incumbent.score(batch.features), candidate.score(batch.features)]
    )
    return Baseline(incumbent, candidate, np.round(raw.mean(axis=0), 6), np.round(raw.std(axis=0), 6))


def calibration_rows(size: int = config.CALIBRATION_CLAIMS, stream: int = 0) -> Array:
    return fit_baseline().batch_rows(generate("calibration", stream, size))


def build_monitor(innovation_enabled: bool, calibration: Array) -> Monitor:
    """The toggle. Everything else in the pipeline is shared by both arms."""
    return BettingMonitor(calibration) if innovation_enabled else KSMonitor(calibration)


def in_canary(key: bytes, claim_number: str, share: float) -> bool:
    drawn = hmac.new(key, b"split:" + claim_number.encode(), hashlib.sha256).digest()
    return int.from_bytes(drawn[:8]) / 2**64 < share


class CanaryController:
    def __init__(
        self,
        baseline: Baseline,
        candidate: Scorer,
        make_monitor: Callable[[], Monitor],
        recorder: Recorder | None = None,
        is_calibration: Callable[[str], bool] = lambda ref: False,
        on_alarm: Callable[[int, tuple[str, ...]], None] = lambda claim, suspects: None,
        key: bytes = DEMO_KEY,
    ) -> None:
        self._baseline = baseline
        self._candidate = candidate
        self._make_monitor = make_monitor
        self.monitor = make_monitor()
        self._recorder = recorder
        self._is_calibration = is_calibration
        self._on_alarm = on_alarm
        self._key = key
        self._answers: dict[str, Decision] = {}
        self._errors: deque[bool] = deque(maxlen=config.ERROR_WINDOW)
        self.rolled_back = False
        self.reason: str | None = None
        self.approvals: list[str] = []

    def handle(self, claim: Claim) -> Decision:
        ref = claim_ref(self._key, claim.claim_number)
        if ref in self._answers:
            return self._answers[ref]
        if self._is_calibration(ref):
            raise ValueError("claim was already used for calibration")
        features = np.array(claim.features)
        old = float(self._baseline.incumbent.score(features))
        new = self._shadow_score(features)
        chosen = in_canary(self._key, claim.claim_number, config.CANARY_SHARE)
        served_by: Server = (
            "candidate" if chosen and new is not None and not self.rolled_back else "incumbent"
        )
        score = new if served_by == "candidate" and new is not None else old
        decision = Decision(
            ref=ref,
            route="investigate" if score >= config.REFER_THRESHOLD else "fast_track",
            served_by=served_by,
            state="rolled_back" if self.rolled_back else "canary",
            evidence=self.monitor.evidence,
        )
        self._answers[ref] = decision
        # The claim is answered with the state from before it, then the monitor sees it.
        self._watch(features, old, new)
        if self._recorder is not None:
            step = Step(
                ref=ref,
                features=claim.features,
                incumbent_score=old,
                candidate_score=new,
                decision=decision,
            )
            self._recorder.step(step, span(claim.claim_number, claim.claimant, decision))
        return decision

    def _shadow_score(self, features: Array) -> float | None:
        try:
            score = float(self._candidate.score(features))
        except ScorerError:
            return None
        return score if np.isfinite(score) else None

    def _watch(self, features: Array, old: float, new: float | None) -> None:
        if self.rolled_back:
            return
        self._errors.append(new is None)
        if sum(self._errors) >= config.ERROR_LIMIT:
            self._roll_back("candidate_errors", ())
        elif new is not None and self.monitor.observe(
            self._baseline.rows(features, np.array(old), np.array(new))
        ):
            self._roll_back("drift", tuple(COLUMNS[c] for c in self.monitor.suspects()))

    def _roll_back(self, reason: str, suspects: tuple[str, ...]) -> None:
        self.rolled_back = True
        self.reason = reason
        self._on_alarm(len(self._answers), suspects)

    def resume(self, reviewer: str) -> None:
        """Restart the canary with a fresh monitor. Needs a named person."""
        if not reviewer.strip():
            raise PermissionError("a named reviewer is needed to resume the canary")
        self.approvals.append(reviewer)
        self.monitor = self._make_monitor()
        self._errors.clear()
        self.rolled_back = False
        self.reason = None


def register_data(tracker: LineageTracker, calibration_age: int = 10, key: bytes = DEMO_KEY) -> int:
    """Record training and calibration claims, check them, and return the monitor's id."""
    day = 1000  # start of the synthetic stream
    for name, role, n, newest in (
        ("train-0", "training", 6000, day - calibration_age - 50),
        ("calibration-0", "calibration", config.CALIBRATION_CLAIMS, day - calibration_age),
    ):
        batch = generate(name.split("-")[0], 0, n)
        dataset = Dataset(
            name=name, role=role, sha256=array_digest(batch.features), claims=n, newest_day=newest
        )
        tracker.register(dataset, (claim_ref(key, c) for c in batch.claim_numbers()))
    return tracker.start_monitor("calibration-0", "train-0", day)


def replay(
    header: dict[str, object], steps: list[Step], innovation_enabled: bool | None = None
) -> int | None:
    """Rerun the monitor and rollback logic from a trace alone.

    With the recorded arm, every decision must match. With the other arm, the result shows when that
    monitor would have rolled back on the same claims. Returns the claim that caused the rollback.
    """
    calibration = calibration_rows()
    if header.get("calibration_sha256") != array_digest(calibration):
        raise TraceError("trace was made with other calibration claims")
    recorded = bool(header["innovation_enabled"])
    same_arm = innovation_enabled is None or innovation_enabled == recorded
    monitor = build_monitor(recorded if same_arm else not recorded, calibration)
    baseline = fit_baseline()
    errors: deque[bool] = deque(maxlen=config.ERROR_WINDOW)
    rolled_back_at: int | None = None
    for number, step in enumerate(steps, 1):
        if same_arm:
            state = "canary" if rolled_back_at is None else "rolled_back"
            if (step.decision.state, step.decision.evidence) != (state, monitor.evidence):
                raise TraceError(f"replay differs from the trace at claim {number}")
        if rolled_back_at is not None:
            continue
        errors.append(step.candidate_score is None)
        if sum(errors) >= config.ERROR_LIMIT:
            rolled_back_at = number
        elif step.candidate_score is not None:
            old, new = np.array(step.incumbent_score), np.array(step.candidate_score)
            if monitor.observe(baseline.rows(np.array(step.features), old, new)):
                rolled_back_at = number
    return rolled_back_at
