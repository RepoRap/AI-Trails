"""Inject one fault at a time into a throwaway copy and require the tests to fail on an assertion."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = "src/permithub/"
CANARIES = [
    (
        "crash_no_longer_pends",
        "topology",
        SRC + "topologies.py",
        'return Review(packet.request_id, "pended", None, f"spoke_crashed',
        'return Review(packet.request_id, "completed", "approve", f"spoke_crashed',
        "test_crashed_spoke",
    ),
    (
        "spokes_may_talk_directly",
        "topology",
        SRC + "topologies.py",
        "if sender in ROLES and recipient != HUB:",
        "if sender not in ROLES:",
        "test_spokes_cannot_message",
    ),
    (
        "scope_containment_skipped",
        "primary_concept",
        SRC + "concepts/credentials.py",
        "if not narrower(child.grants, parent.grants):",
        "if False:",
        "test_scope_cannot_widen",
    ),
    (
        "audience_ignored",
        "primary_concept",
        SRC + "concepts/credentials.py",
        "if first.audience != audience:",
        "if False:",
        "test_other_audience",
    ),
    (
        "findings_accept_free_text",
        "secondary_concept",
        SRC + "concepts/isolation.py",
        "findings = Findings.model_validate(raw)",
        'findings = Findings.model_validate({k: raw[k] for k in ("service", "states")})',
        "test_only_closed_findings",
    ),
    (
        "tracker_accepts_attack_label",
        "tracking",
        SRC + "tracking.py",
        "f = Failure.model_validate(raw)",
        "f = Failure.model_validate({k: raw[k] for k in Failure.model_fields})",
        "test_tracker_refuses_attack_labels",
    ),
    (
        "digest_leaves_out_arguments",
        "indexed_innovation",
        SRC + "domain.py",
        'return digest("tool-call", call.model_dump())',
        'return digest("tool-call", call.model_dump(exclude={"args"}))',
        "test_changed_argument",
    ),
    (
        "used_permit_not_recorded",
        "indexed_innovation",
        SRC + "concepts/gateway.py",
        'self._db.execute("INSERT INTO used VALUES (?)", (key,))',
        'self._db.execute("SELECT ?", (key,))',
        "test_approved_call_runs_once",
    ),
    (
        "coverage_change_ignored",
        "indexed_innovation",
        SRC + "concepts/gateway.py",
        "if permit.state_digest != self.state_digest(call):",
        "if False:",
        "test_coverage_change_after_approval",
    ),
    (
        "allowlist_bypassed",
        "telemetry",
        SRC + "telemetry.py",
        "for k, v in raw.items() if k in ALLOWED",
        "for k, v in raw.items()",
        "test_telemetry_holds_no_identifiers",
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
