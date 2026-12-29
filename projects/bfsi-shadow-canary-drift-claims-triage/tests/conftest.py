from pathlib import Path

import numpy as np
import pytest

from canarywatch.providers import FaultyScorer
from canarywatch.synthetic import generate
from canarywatch.telemetry import Recorder
from canarywatch.topologies import CanaryController, build_monitor, calibration_rows, fit_baseline


@pytest.fixture(scope="session")
def baseline():
    return fit_baseline()


@pytest.fixture(scope="session")
def calibration():
    return calibration_rows()


@pytest.fixture
def rng():
    return np.random.default_rng(7)


@pytest.fixture
def serve(baseline, calibration):
    """Serve a stream; returns the controller and its decisions."""

    def run(
        n, shift=None, change_at=0, enabled=True, fault=None, out: Path | None = None, stream=0, header=None
    ):
        from canarywatch.domain import array_digest

        batch = generate("validation", stream, n, shift, change_at)
        default = {"innovation_enabled": enabled, "calibration_sha256": array_digest(calibration)}
        recorder = Recorder(out, header or default) if out else None
        controller = CanaryController(
            baseline,
            FaultyScorer(baseline.candidate, fault or (lambda call: float(batch.candidate_offset[call]))),
            lambda: build_monitor(enabled, calibration),
            recorder,
        )
        decisions = [controller.handle(batch.claim(i)) for i in range(n)]
        if recorder:
            recorder.close()
        return controller, decisions, batch

    return run
