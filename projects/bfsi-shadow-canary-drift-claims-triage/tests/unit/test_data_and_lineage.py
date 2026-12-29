import numpy as np
import pytest

from canarywatch import config
from canarywatch.synthetic import COL, SHIFTS, SPLITS, generate
from canarywatch.tracking import Dataset, LineageError, LineageTracker


def dataset(name, role, newest=90, **extra):
    return Dataset(name=name, role=role, sha256="0" * 64, claims=2, newest_day=newest, **extra)


def tracker(calibration_refs=("c", "d"), **calibration):
    lineage = LineageTracker(":memory:")
    lineage.register(dataset("train", "training", 40), ["a", "b"])
    lineage.register(dataset("cal", "calibration", **calibration), calibration_refs)
    return lineage


def test_fit_data_is_accepted_and_alarm_is_recorded():
    lineage = tracker()
    monitor = lineage.start_monitor("cal", "train", day=100)
    lineage.record_alarm(monitor, 77, ("garage_distance",))
    (row,) = lineage.report()
    assert (row["age_days"], row["alarm_at"], row["suspects"]) == (10, 77, "garage_distance")


def test_overlap_with_training_is_refused():
    with pytest.raises(LineageError, match="overlap"):
        tracker(("b", "c")).start_monitor("cal", "train", day=100)


@pytest.mark.parametrize("day", [90 + config.MAX_CALIBRATION_AGE_DAYS + 1, 89])
def test_stale_or_future_calibration_is_refused(day):
    with pytest.raises(LineageError, match="days old"):
        tracker().start_monitor("cal", "train", day=day)


def test_oldest_allowed_calibration_is_accepted():
    assert tracker().start_monitor("cal", "train", day=90 + config.MAX_CALIBRATION_AGE_DAYS) == 1


def test_other_feature_version_is_refused():
    with pytest.raises(LineageError, match="feature version"):
        tracker(feature_version="old").start_monitor("cal", "train", day=100)


def test_unregistered_and_changed_data_are_refused():
    lineage = tracker()
    with pytest.raises(LineageError, match="not registered"):
        lineage.start_monitor("missing", "train", day=100)
    with pytest.raises(LineageError, match="different contents"):
        lineage.register(dataset("cal", "calibration", newest=91), ["c", "d"])


def test_splits_share_no_claims():
    rows = {s: {tuple(r) for r in generate(s, 0, 1000).features} for s in SPLITS}
    numbers = {s: set(generate(s, 0, 1000).claim_numbers()) for s in SPLITS}
    names = list(SPLITS)
    for i, a in enumerate(names):
        for b in names[i + 1 :]:
            assert not rows[a] & rows[b]
            assert not numbers[a] & numbers[b]


@pytest.mark.parametrize("shift", SHIFTS)
def test_shift_leaves_earlier_claims_unchanged(shift):
    clean, moved = generate("test", 3, 1000), generate("test", 3, 1000, shift, 400)
    assert np.array_equal(clean.features[:400], moved.features[:400])
    changed = not np.array_equal(clean.features[400:], moved.features[400:])
    assert changed or moved.candidate_offset[400:].all()


def test_spread_shift_keeps_the_mean():
    x = generate("test", 0, 40_000, "spread", 0).features[:, COL["note_length"]]
    assert x.mean() == pytest.approx(60, abs=0.5)
    assert x.std() == pytest.approx(27, abs=0.5)


def test_unknown_shift_is_an_error():
    with pytest.raises(ValueError, match="unknown shift"):
        generate("test", 0, 10, "nope")
