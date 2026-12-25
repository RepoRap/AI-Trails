"""Inject one fault at a time into a throwaway copy and require the tests to fail on an assertion."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = "src/judgegate/"
CANARIES = [
    (
        "crash_no_longer_blocks",
        "topology",
        SRC + "topologies.py",
        '{"decision": "BLOCK", "reason": f"stage_error:',
        '{"decision": "RELEASE", "reason": f"stage_error:',
        "test_crashed_stage",
    ),
    (
        "calibration_variance_dropped",
        "primary_concept",
        SRC + "concepts/calibration.py",
        "math.sqrt(sampling_var + calibration_var)",
        "math.sqrt(sampling_var)",
        "test_interval_covers_truth or test_matches_worked_example",
    ),
    (
        "citation_check_skipped",
        "secondary_concept",
        SRC + "concepts/grounding.py",
        "clause = item.clauses.get(envelope.citations[0])",
        "clause = item.clauses.get(envelope.citations[0], next(iter(item.clauses.values())))",
        "test_wrong_kinds_that_must_always_fail",
    ),
    (
        "test_lock_removed",
        "tracking",
        SRC + "tracking.py",
        "if row[0] != config.digest():",
        "if False:",
        "test_one_release_configuration",
    ),
    (
        "gate_reads_test_labels",
        "leakage",
        SRC + "domain.py",
        "Role.GATE: frozenset(),",
        "Role.GATE: frozenset({Split.TEST}),",
        "test_each_role_reads_only",
    ),
    (
        "gate_uses_point_estimate",
        "indexed_innovation",
        SRC + "concepts/calibration.py",
        "if estimate.lower > tau:",
        "if estimate.point > tau:",
        "test_decision_uses_the_whole_interval",
    ),
    (
        "false_positive_rate_ignored",
        "indexed_innovation",
        SRC + "concepts/calibration.py",
        "point = (rate - cal.fpr) / separation",
        "point = rate / cal.tpr",
        "test_correction_inverts",
    ),
    (
        "redaction_bypassed",
        "telemetry",
        SRC + "telemetry.py",
        "json.loads(redact(json.dumps(event, sort_keys=True, default=str)))",
        "json.loads(json.dumps(event, sort_keys=True, default=str))",
        "test_identifiers_never_reach",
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
