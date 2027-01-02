"""Inject one fault at a time into a throwaway copy and require the tests to fail on an assertion."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = "src/creditmemo/"
CANARIES = [
    (
        "stale_write_accepted",
        "topology",
        SRC + "topologies.py",
        "if self._entries.get(name, (0, None))[0] != version:",
        "if False:",
        "test_stale_write",
    ),
    (
        "repeated_state_not_noticed",
        "topology",
        SRC + "topologies.py",
        "if state in states:",
        "if False:",
        "test_repeated_state",
    ),
    (
        "merged_note_forgets_a_source",
        "primary_concept",
        SRC + "concepts/memory.py",
        '"origins": frozenset(o for c in group for o in c.origins),',
        '"origins": group[0].origins,',
        "test_joined_claim",
    ),
    (
        "token_budget_ignored",
        "primary_concept",
        SRC + "concepts/memory.py",
        "while self.size() > budget:",
        "while False:",
        "test_compaction_meets",
    ),
    (
        "policy_does_not_shorten",
        "secondary_concept",
        SRC + "concepts/policy.py",
        '"end": min(approval.end, approval.start + rule["max_days"]),',
        '"end": approval.end,',
        "test_policy",
    ),
    (
        "officer_never_asked",
        "secondary_concept",
        SRC + "session.py",
        "call = self._officer.decide(request, asked)",
        "call = None",
        "reaches_the_officer",
    ),
    (
        "settings_chosen_on_test",
        "tracking",
        SRC + "tracking.py",
        'if split == "test":',
        "if False:",
        "test_settings",
    ),
    (
        "scopes_added_up",
        "indexed_innovation",
        SRC + "domain.py",
        "purposes=self.purposes & other.purposes,",
        "purposes=self.purposes | other.purposes,",
        "test_meet or test_merged_purposes",
    ),
    (
        "withdrawal_misses_copies",
        "indexed_innovation",
        SRC + "concepts/receipts.py",
        "if revoked:",
        "if revoked and name == receipt:",
        "test_withdrawal or test_withdrawn",
    ),
    (
        "only_the_copy_is_spent",
        "indexed_innovation",
        SRC + "concepts/receipts.py",
        "involved = {row[0] for r in receipts for row in self._family(r)}",
        "involved = set(receipts)",
        "test_one_use_is_shared",
    ),
    (
        "documents_create_receipts",
        "indexed_innovation",
        SRC + "concepts/memory.py",
        'return self._add(day, text, extract(text, day, "document"))',
        "return self.officer_says(text, day)",
        "test_document_with",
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
