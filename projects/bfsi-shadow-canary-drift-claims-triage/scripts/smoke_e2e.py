"""Drive the command line through a full lifecycle, including its failure paths."""

import json
import os
import resource
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ENV = {**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src")}


def main() -> int:
    checks: dict[str, bool] = {}
    with tempfile.TemporaryDirectory() as tmp:

        def cli(out: str, *args: str) -> subprocess.CompletedProcess[str]:
            command = [sys.executable, "-m", "canarywatch.cli", "--out", str(Path(tmp) / out), *args]
            return subprocess.run(command, capture_output=True, text=True, timeout=120, check=False, env=ENV)

        start = time.perf_counter()
        calm = cli("calm", "run", "--claims", "800")
        first_run_s = time.perf_counter() - start
        checks["calm_stream_keeps_the_canary"] = calm.returncode == 0
        shifted = cli("ring", "run", "--shift", "ring")
        report = json.loads(shifted.stdout)
        checks["shift_rolls_back"] = shifted.returncode == 3 and report["reason"] == "drift"
        checks["alarm_comes_after_the_shift"] = report["rolled_back_at_claim"] > 500
        checks["moved_column_named"] = "garage_distance" in report["suspects"]
        checks["control_arm_runs"] = cli("ks", "run", "--shift", "ring", "--arm", "control").returncode == 3
        crashed = cli("crash", "run", "--claims", "300", "--crash-at", "100")
        checks["candidate_crash_rolls_back"] = json.loads(crashed.stdout)["reason"] == "candidate_errors"
        checks["every_claim_still_answered"] = json.loads(crashed.stdout)["claims"] == 300
        replayed = cli("ring", "replay")
        checks["trace_replays"] = (
            json.loads(replayed.stdout)["rolled_back_at_claim"] == report["rolled_back_at_claim"]
        )
        checks["other_arm_replays"] = cli("ring", "replay", "--arm", "control").returncode == 3
        entry = json.loads(cli("ring", "lineage").stdout)[0]
        checks["lineage_persisted"] = entry["alarm_at"] == report["rolled_back_at_claim"]
        checks["stale_calibration_refused"] = cli("stale", "run", "--calibration-age", "120").returncode == 4
        checks["bad_length_is_an_error"] = cli("x", "run", "--claims", "0").returncode == 2
        checks["bad_shift_is_an_error"] = cli("x", "run", "--shift", "nope").returncode == 2
        checks["missing_trace_is_an_error"] = cli("nowhere", "replay").returncode == 5
        trace = Path(tmp) / "ring/trace.jsonl"
        trace.write_text(trace.read_text().replace("canary", "Canary", 1))
        checks["edited_trace_refused"] = cli("ring", "replay").returncode == 5
    peak = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss / 1024
    checks["memory_under_512_mb"] = peak < 512
    print(json.dumps({"checks": checks, "peak_rss_mb": round(peak, 1), "first_run_s": round(first_run_s, 2)}))
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
