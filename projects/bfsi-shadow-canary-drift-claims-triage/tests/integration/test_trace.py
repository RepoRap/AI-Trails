import json

import pytest

from canarywatch.telemetry import TraceError, read_trace
from canarywatch.topologies import replay


@pytest.mark.parametrize("enabled", [True, False])
def test_trace_replays_to_the_same_rollback(serve, tmp_path, enabled):
    _, decisions, _ = serve(1200, "ring", 200, enabled, out=tmp_path)
    header, steps = read_trace(tmp_path / "trace.jsonl")
    rolled_back_at = [d.state for d in decisions].index("rolled_back")
    assert replay(header, steps) == rolled_back_at


def test_trace_with_candidate_errors_replays(serve, tmp_path):
    serve(80, fault=lambda call: None if call in (5, 40, 41, 42) else 0.0, out=tmp_path)
    header, steps = read_trace(tmp_path / "trace.jsonl")
    assert replay(header, steps) == 42


def test_other_arm_can_be_tried_on_a_recorded_trace(serve, tmp_path):
    control, _, _ = serve(1200, "ring", 200, False)
    serve(1200, "ring", 200, True, out=tmp_path)
    header, steps = read_trace(tmp_path / "trace.jsonl")
    assert control.rolled_back
    assert replay(header, steps, innovation_enabled=False) % 25 == 0


def test_two_runs_write_identical_files(serve, tmp_path):
    for name in ("a", "b"):
        serve(400, "template", 100, out=tmp_path / name)
    for file in ("trace.jsonl", "telemetry.jsonl"):
        assert (tmp_path / "a" / file).read_bytes() == (tmp_path / "b" / file).read_bytes()


def test_replay_needs_the_same_calibration_claims(serve, tmp_path):
    serve(50, out=tmp_path, header={"innovation_enabled": True, "calibration_sha256": "other"})
    with pytest.raises(TraceError, match="calibration"):
        replay(*read_trace(tmp_path / "trace.jsonl"))


def test_replay_notices_a_resealed_decision(serve, tmp_path):
    """Someone who rebuilds the whole chain still cannot make a false alarm-free history replay."""
    serve(1200, "ring", 200, out=tmp_path)
    header, steps = read_trace(tmp_path / "trace.jsonl")
    calm = [
        s.model_copy(update={"decision": s.decision.model_copy(update={"state": "canary"})}) for s in steps
    ]
    with pytest.raises(TraceError, match="replay differs"):
        replay(header, calm)


def test_telemetry_has_one_line_per_claim_and_only_allowed_fields(serve, tmp_path):
    from canarywatch.telemetry import ALLOWED

    serve(50, out=tmp_path)
    lines = [json.loads(x) for x in (tmp_path / "telemetry.jsonl").read_text().splitlines()]
    assert len(lines) == 50
    assert all(set(line) == ALLOWED for line in lines)
