"""Statistical checks on seeded streams. The seeds are fixed, so these cannot fail at random."""

import numpy as np

from canarywatch.concepts.monitors import BettingMonitor
from canarywatch.synthetic import generate
from canarywatch.topologies import calibration_rows, fit_baseline


def alarm(stream, target, n, size=1000, shift=None):
    rows = fit_baseline().batch_rows(generate("validation", 500 + stream, n, shift, 300 if shift else 0))
    monitor = BettingMonitor(calibration_rows(size, 500 + stream), target)
    return next((i for i, row in enumerate(rows, 1) if monitor.observe(row)), None)


def test_clean_streams_reach_the_nominal_run_length():
    """Burn-in adds 60 claims without risk, so the estimate should clear a low target of 200."""
    alarms = [alarm(i, 200.0, 3000) for i in range(80)]
    count = sum(a is not None for a in alarms)
    assert sum(a or 3000 for a in alarms) / count >= 200


def test_shifted_streams_alarm_sooner_than_clean_ones():
    clean = [alarm(i, 2000.0, 1300) or 1300 for i in range(20)]
    moved = [alarm(i, 2000.0, 1300, shift="ring") or 1300 for i in range(20)]
    assert np.mean(moved) < np.mean(clean) - 200
