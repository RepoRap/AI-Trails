"""Inject one fault at a time into a throwaway copy and require the tests to fail on an assertion."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = "src/canarywatch/"
CANARIES = [
    (
        "rollback_does_not_latch",
        "topology",
        SRC + "topologies.py",
        "        self.rolled_back = True\n        self.reason = reason",
        "        self.rolled_back = False\n        self.reason = reason",
        "test_repeated_candidate_errors",
    ),
    (
        "canary_share_ignored",
        "topology",
        SRC + "topologies.py",
        "return int.from_bytes(drawn[:8]) / 2**64 < share",
        "return int.from_bytes(drawn[:8]) / 2**64 < 1.0",
        "test_canary_share",
    ),
    (
        "column_correction_dropped",
        "primary_concept",
        SRC + "concepts/monitors.py",
        "corrected = level / columns",
        "corrected = level",
        "test_ks_level_is_split",
    ),
    (
        "trace_chain_not_checked",
        "secondary_concept",
        SRC + "telemetry.py",
        'if entry["chain"] != expected:',
        "if False:",
        "test_edited_trace",
    ),
    (
        "telemetry_allowlist_bypassed",
        "secondary_concept",
        SRC + "telemetry.py",
        "for k, v in raw.items() if k in ALLOWED",
        "for k, v in raw.items()",
        "test_logs_hold_no_personal",
    ),
    (
        "training_overlap_accepted",
        "tracking",
        SRC + "tracking.py",
        "if self.shared(calibration, training):",
        "if False:",
        "test_overlap_with_training",
    ),
    (
        "stale_calibration_accepted",
        "tracking",
        SRC + "tracking.py",
        "if not 0 <= age <= config.MAX_CALIBRATION_AGE_DAYS:",
        "if age < 0:",
        "test_stale_or_future",
    ),
    (
        "learns_before_betting",
        "indexed_innovation",
        SRC + "concepts/monitors.py",
        "        self._bet(row)\n        self._learn(row)",
        "        self._learn(row)\n        self._bet(row)",
        "test_bet_is_fixed",
    ),
    (
        "payoff_not_centred",
        "indexed_innovation",
        SRC + "concepts/monitors.py",
        "self.null_mean = float(self.witness(self._calibration).mean())",
        "self.null_mean = 0.0",
        "test_payoff_is_centred",
    ),
    (
        "evidence_not_carried",
        "indexed_innovation",
        SRC + "concepts/monitors.py",
        "self._evidence = (1.0 + self._evidence) *",
        "self._evidence = 1.0 *",
        "test_evidence_accumulates",
    ),
]


def run_tests(root: Path, selector: str) -> subprocess.CompletedProcess[str]:
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    command = [sys.executable, "-m", "pytest", "-x", "-k", selector, "tests"]
    return subprocess.run(
        command, cwd=root, env=env, capture_output=True, text=True, timeout=240, check=False
    )


def main() -> int:
    results = []
    for name, axis, target, old, new, selector in CANARIES:
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / "project"
            shutil.copytree(ROOT, copy, ignore=shutil.ignore_patterns("__pycache__", ".git"))
            before = run_tests(copy, selector)
            source = (copy / target).read_text()
            if source.count(old) != 1:
                raise SystemExit(f"{name}: patch target not found exactly once")
            (copy / target).write_text(source.replace(old, new))
            after = run_tests(copy, selector)
        # Exit code 1 means tests ran and failed; 2 or more would be a collection or usage error.
        assertion = (
            "AssertionError" in after.stdout
            or "DID NOT RAISE" in after.stdout
            or "E       assert" in after.stdout
        )
        killed = before.returncode == 0 and after.returncode == 1 and assertion
        results.append({"name": name, "axis": axis, "status": "KILLED" if killed else "SURVIVED"})
        if not killed:
            print(name, before.returncode, after.stdout[-1500:], file=sys.stderr)
    rate = sum(r["status"] == "KILLED" for r in results) / len(results)
    print(json.dumps({"kill_rate": rate, "canaries": results}))
    return 0 if rate == 1.0 else 1


if __name__ == "__main__":
    sys.exit(main())
