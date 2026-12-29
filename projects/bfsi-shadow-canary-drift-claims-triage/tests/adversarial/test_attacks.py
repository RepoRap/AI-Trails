import json

import pytest
from pydantic import ValidationError

from canarywatch.domain import Claim, claim_ref
from canarywatch.synthetic import generate
from canarywatch.telemetry import TraceError, read_trace
from canarywatch.topologies import DEMO_KEY, CanaryController, build_monitor


def test_resubmitted_claims_add_no_evidence(baseline, calibration):
    """Sending one odd claim a thousand times must not trigger a rollback."""
    controller = CanaryController(baseline, baseline.candidate, lambda: build_monitor(True, calibration))
    batch = generate("validation", 0, 300)
    for i in range(300):
        controller.handle(batch.claim(i))
    before = controller.monitor.evidence
    first = controller.handle(batch.claim(7))
    assert all(controller.handle(batch.claim(7)) == first for _ in range(1000))
    assert controller.monitor.evidence == before
    assert not controller.rolled_back


def test_calibration_claim_in_the_stream_is_refused(baseline, calibration):
    claim = generate("calibration", 0, 1).claim(0)
    known = claim_ref(DEMO_KEY, claim.claim_number)
    controller = CanaryController(
        baseline,
        baseline.candidate,
        lambda: build_monitor(True, calibration),
        is_calibration=lambda r: r == known,
    )
    with pytest.raises(ValueError, match="calibration"):
        controller.handle(claim)


def edit(path, change):
    lines = path.read_text().splitlines()
    change(lines)
    path.write_text("\n".join(lines) + "\n")


def lower_evidence(lines):
    entry = json.loads(lines[30])
    entry["body"] = entry["body"].replace('"evidence": ', '"evidence": 0')
    lines[30] = json.dumps(entry)


@pytest.mark.parametrize(
    "change",
    [
        lower_evidence,
        lambda lines: lines.pop(20),
        lambda lines: lines.pop(),
        lambda lines: lines.insert(20, lines[20]),
        lambda lines: lines.__setitem__(20, "not json"),
        lambda lines: lines.__setitem__(slice(20, 22), lines[21:19:-1]),
    ],
    ids=["edited", "removed", "cut_short", "repeated", "garbled", "reordered"],
)
def test_edited_trace_is_refused(serve, tmp_path, change):
    serve(100, out=tmp_path)
    path = tmp_path / "trace.jsonl"
    assert len(read_trace(path)[1]) == 100
    edit(path, change)
    with pytest.raises(TraceError):
        read_trace(path)


def test_logs_hold_no_personal_details(serve, tmp_path):
    _, _, batch = serve(60, out=tmp_path)
    text = (tmp_path / "trace.jsonl").read_text() + (tmp_path / "telemetry.jsonl").read_text()
    for i in range(60):
        claim = batch.claim(i)
        for value in (claim.claim_number, claim.policy_number, claim.claimant):
            assert value not in text


@pytest.mark.parametrize("bad", [float("nan"), float("inf")])
def test_non_finite_features_are_refused(bad):
    good = generate("validation", 0, 1).claim(0)
    with pytest.raises(ValidationError):
        Claim(**{**good.model_dump(), "features": (bad, *good.features[1:])})


def test_wrong_shape_and_extra_fields_are_refused():
    good = generate("validation", 0, 1).claim(0).model_dump()
    with pytest.raises(ValidationError):
        Claim(**{**good, "features": good["features"][:-1]})
    with pytest.raises(ValidationError):
        Claim(**good, fraud=True)
