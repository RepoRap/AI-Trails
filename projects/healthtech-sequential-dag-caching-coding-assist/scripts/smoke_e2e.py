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
NOTE = "Meera Iyer MRN 12345678 fracture of left wrist, initial encounter"


def main() -> int:
    checks: dict[str, bool] = {}
    with tempfile.TemporaryDirectory() as tmp:

        def cli(out: str, *args: str) -> subprocess.CompletedProcess[str]:
            command = [sys.executable, "-m", "codecache.cli", "--out", str(Path(tmp) / out), *args]
            return subprocess.run(command, capture_output=True, text=True, timeout=120, check=False, env=ENV)

        def one(request: str, note: str, *scope: str) -> dict:
            args = ("code", "--request-id", request, "--patient", "Meera Iyer", "--note", note)
            return json.loads(cli("single", *scope, *args).stdout)

        start = time.perf_counter()
        first = cli("t", "run", "--notes", "1200")
        first_run_s = time.perf_counter() - start
        report = json.loads(first.stdout)
        checks["run_completes_in_budget"] = first.returncode == 0
        checks["cache_and_coder_both_used"] = min(report["sources"].values()) > 0
        checks["audits_recorded"] = report["economics"]["audits"] > 0
        checks["repeat_run_changes_nothing"] = json.loads(cli("t", "run", "--notes", "1200").stdout) == report
        control = json.loads(cli("c", "--arm", "control", "run", "--notes", "1200").stdout)
        checks["control_has_no_error_estimate"] = control["economics"]["burn_rate"] is None
        checks["other_arm_on_same_journal_refused"] = (
            cli("t", "--arm", "control", "run", "--notes", "10").returncode == 4
        )
        down = json.loads(cli("d", "run", "--notes", "300", "--coder-down-at", "100").stdout)
        checks["outage_goes_to_people"] = down["sources"]["human"] > 0
        checks["every_note_accounted_for"] = sum(down["sources"].values()) == 300
        single = one("a", NOTE)
        checks["single_note_coded"] = single["code"] == "SX-FRWR.LA" and single["source"] == "coder"
        checks["repeat_request_same_answer"] = one("a", NOTE) == single
        checks["other_hospital_not_served_from_cache"] = (
            one("b", NOTE, "--hospital", "south")["source"] == "coder"
        )
        checks["staff_name_goes_to_a_person"] = one("c", NOTE + " by Dr Rao")["source"] == "human"
        checks["reused_id_refused"] = (
            cli("single", "code", "--request-id", "a", "--patient", "X Y", "--note", "sprain").returncode == 2
        )
        checks["bad_length_is_an_error"] = cli("x", "run", "--notes", "0").returncode == 2
        checks["bad_hospital_is_an_error"] = (
            cli("x", "--hospital", "../etc", "run", "--notes", "5").returncode == 2
        )
        logs = (Path(tmp) / "single/telemetry.jsonl").read_text().casefold()
        database = sqlite3.connect(Path(tmp) / "single/journal.sqlite")
        stored = str(database.execute("SELECT output FROM stages").fetchall()).casefold()
        database.close()
        checks["no_identifiers_stored"] = not any(w in logs + stored for w in ("meera", "iyer", "12345678"))
    peak = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss / 1024
    checks["memory_under_512_mb"] = peak < 512
    print(json.dumps({"checks": checks, "peak_rss_mb": round(peak, 1), "first_run_s": round(first_run_s, 2)}))
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
