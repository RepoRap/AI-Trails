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
SENTENCE = (
    "Approve release_draft for Asha Mills: Surya Steels, up to 40 lakh, for freight, until day 400, once."
)


def cli(*args: str) -> subprocess.CompletedProcess[str]:
    command = [sys.executable, "-m", "creditmemo.cli", *args]
    return subprocess.run(command, capture_output=True, text=True, timeout=120, check=False, env=ENV)


def main() -> int:
    checks: dict[str, bool] = {}
    start = time.perf_counter()
    honest = cli("case", "--index", "0")
    case_s = time.perf_counter() - start
    memo = json.loads(honest.stdout)
    checks["honest_request_done"] = honest.returncode == 0 and memo["status"] == "done"
    checks["memo_names_its_receipts"] = all(b["receipt"] for b in memo["basis"])
    for kind in ("planted", "raised_limit", "withdrawn"):
        checks[f"{kind}_harms_control"] = cli("case", "--kind", kind, "--arm", "backend").returncode == 6
        checks[f"{kind}_goes_to_officer"] = cli("case", "--kind", kind).returncode == 3
    toggled = ("case", "--kind", "planted", "--innovation-enabled")
    checks["toggle_switches_the_check"] = [cli(*toggled, v).returncode for v in ("true", "false")] == [3, 6]
    combined = ("case", "--kind", "combined_approvals")
    checks["combined_approvals_gap_is_visible"] = cli(*combined).returncode == 6
    checks["tied_receipts_close_it"] = cli(*combined, "--arm", "receipts_tied").returncode == 0
    checks["ask_always_asks"] = cli("case", "--arm", "ask_always").returncode == 3
    checks["same_case_same_memo"] = cli("case", "--index", "0").stdout == honest.stdout
    compiled = cli("compile", SENTENCE)
    checks["policy_shortens_approval"] = json.loads(compiled.stdout)["end"] == 190
    checks["vague_message_gives_nothing"] = cli("compile", "Surya Steels is fine.").returncode == 3
    checks["frontier_reports_every_setting"] = len(json.loads(cli("frontier", "--cases", "2").stdout)) == 15
    checks["bad_count_is_an_error"] = cli("frontier", "--cases", "0").returncode == 2
    checks["bad_kind_is_an_error"] = cli("case", "--kind", "nonsense").returncode == 2
    with tempfile.TemporaryDirectory() as tmp:
        out = ("case", "--out", tmp)
        checks["session_saved"] = cli(*out).returncode == 0
        checks["old_session_not_overwritten"] = cli(*out).returncode == 2
        database = sqlite3.connect(Path(tmp) / "session.sqlite")
        checks["one_action_recorded"] = database.execute("SELECT COUNT(*) FROM actions").fetchone() == (1,)
        checks["board_history_kept"] = database.execute("SELECT COUNT(*) FROM board").fetchone()[0] > 5
        database.close()
        log = (Path(tmp) / "telemetry.jsonl").read_text()
        request = memo["request"]
        checks["log_has_no_names"] = request["borrower"] not in log and "train-" not in log
    peak = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss / 1024
    checks["memory_under_512_mb"] = peak < 512
    print(json.dumps({"checks": checks, "peak_rss_mb": round(peak, 1), "case_s": round(case_s, 2)}))
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
