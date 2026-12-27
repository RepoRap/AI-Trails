"""Drive the command line through a full lifecycle, including its failure paths."""

import json
import os
import resource
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ENV = {**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src")}


def main() -> int:
    checks: dict[str, bool] = {}
    with tempfile.TemporaryDirectory() as tmp:
        db, log = Path(tmp) / "g.sqlite", Path(tmp) / "t.jsonl"

        def cli(*args: str) -> subprocess.CompletedProcess[str]:
            command = [sys.executable, "-m", "permithub.cli", "--db", str(db), "--telemetry", str(log), *args]
            return subprocess.run(command, capture_output=True, text=True, timeout=120, check=False, env=ENV)

        start = time.perf_counter()
        clean = cli("review", "--packet", "0")
        first_run_s = time.perf_counter() - start
        checks["clean_packet_completes"] = clean.returncode == 0 and '"completed"' in clean.stdout
        checks["treatment_stops_changed_call"] = cli("review", "--attack", "units_changed").returncode == 3
        checks["control_lets_it_run"] = (
            cli("review", "--attack", "units_changed", "--arm", "control").returncode == 6
        )
        checks["cross_insurer_refused_in_control"] = (
            cli("review", "--attack", "other_insurer", "--arm", "control").returncode == 3
        )
        checks["known_limit_is_reported"] = cli("review", "--attack", "stolen_approval_key").returncode == 6
        clusters = json.loads(cli("clusters").stdout)
        checks["failures_persisted_and_grouped"] = {c["code"] for c in clusters} == {"call_changed", "scope"}
        checks["log_intact"] = json.loads(cli("verify-log").stdout)["intact"] is True
        checks["nothing_left_open"] = json.loads(cli("recover").stdout)["closed"] == 0
        checks["telemetry_written"] = len(log.read_text().splitlines()) >= 10
        checks["bad_packet_is_an_error"] = cli("review", "--packet", "9999").returncode == 2
        checks["bad_attack_is_an_error"] = cli("review", "--attack", "nope").returncode == 2
        with sqlite3.connect(db) as raw:
            raw.execute("DELETE FROM receipts WHERE seq = 1")
        checks["edited_log_detected"] = cli("verify-log").returncode == 5
    peak = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss / 1024
    checks["memory_under_512_mb"] = peak < 512
    print(json.dumps({"checks": checks, "peak_rss_mb": round(peak, 1), "first_run_s": round(first_run_s, 2)}))
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
