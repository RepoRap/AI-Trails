"""Inject one fault at a time into a throwaway copy and require the tests to fail on an assertion."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = "src/codecache/"
CANARIES = [
    (
        "coder_called_again_on_resume",
        "topology",
        SRC + "topologies.py",
        'coded = self._saved(ref, "code") or self._save(ref, "code", self._code(decision, text))',
        "coded = self._code(decision, text)",
        "test_resume_after_any_stage",
    ),
    (
        "coder_failure_serves_cached_answer",
        "topology",
        SRC + "topologies.py",
        """            "answer": None,
            "fresh": None,
            "reason": "coder unavailable",""",
        """            "answer": decision.cached,
            "fresh": None,
            "reason": "coder unavailable",""",
        "test_coder_outage",
    ),
    (
        "hospital_dropped_from_scope",
        "primary_concept",
        SRC + "topologies.py",
        "scope = (hospital, code_set or self._code_set)",
        'scope = ("all", code_set or self._code_set)',
        "test_answers_do_not_cross_hospitals",
    ),
    (
        "side_of_body_ignored",
        "primary_concept",
        SRC + "concepts/cache.py",
        "shelf = self._shelves.get(side_of(text))",
        "shelf = next(iter(self._shelves.values()), None)",
        "test_other_side",
    ),
    (
        "leftover_identifiers_accepted",
        "secondary_concept",
        SRC + "concepts/deid.py",
        "if LEFTOVER.search(text) or any(len(n) > 3 and n in text for n in names):",
        "if False:",
        "test_leftover_identifiers",
    ),
    (
        "text_not_normalised",
        "secondary_concept",
        SRC + "concepts/deid.py",
        "    text = normalise(note)",
        "    text = note",
        "test_disguised_identifiers",
    ),
    (
        "audits_left_out_of_cost",
        "tracking",
        SRC + "tracking.py",
        'route, calls = decision.route, coded["calls"]',
        'route, calls = decision.route, coded["calls"] if decision.route == "miss" else 0',
        "test_audits_are_paid_for",
    ),
    (
        "tuning_reads_test_split",
        "tracking",
        "benchmarks/run_benchmark.py",
        'notes = prepare("validation", stream, "steady")',
        'notes = prepare("test", stream, "steady")',
        "test_tuning_reads_only_validation",
    ),
    (
        "audited_errors_not_in_ledger",
        "indexed_innovation",
        SRC + "concepts/surplus.py",
        "self.ledger.audited_errors += 1",
        "self.ledger.audited_errors += 0",
        "test_audit_estimate",
    ),
    (
        "bins_opened_without_margin",
        "indexed_innovation",
        SRC + "concepts/surplus.py",
        "upper = mean + config.BOUND_WIDTH * np.sqrt(np.cumsum(noise)) * keep / total",
        "upper = mean",
        "test_uncertain_bins",
    ),
    (
        "no_audits",
        "indexed_innovation",
        SRC + "concepts/surplus.py",
        'route = "audit" if uniform("audit", ref) < config.AUDIT_RATE else "hit"',
        'route = "hit"',
        "test_audit_share",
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
