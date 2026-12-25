"""SQLite experiment registry with a one-configuration lock on the test split."""

import json
import sqlite3
from pathlib import Path
from typing import Any

from .config import GateConfig


class TestReuseError(RuntimeError):
    """Raised when a system version is re-tested for release under a different configuration."""

    __test__ = False


class Registry:
    def __init__(self, path: Path | str) -> None:
        self.db = sqlite3.connect(path)
        self.db.executescript(
            """
            CREATE TABLE IF NOT EXISTS runs (
                run_id TEXT PRIMARY KEY, system TEXT NOT NULL, mode TEXT NOT NULL,
                config_digest TEXT NOT NULL, report TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS test_locks (system TEXT PRIMARY KEY, config_digest TEXT NOT NULL);
            """
        )

    def lock_test_split(self, system: str, config: GateConfig) -> None:
        """Bind a system version to its first release configuration."""
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO test_locks VALUES (?, ?)", (system, config.digest()))
        row = self.db.execute("SELECT config_digest FROM test_locks WHERE system = ?", (system,)).fetchone()
        if row[0] != config.digest():
            raise TestReuseError(f"{system} was already tested for release under another configuration")

    def record(self, run_id: str, system: str, mode: str, config: GateConfig, report: dict[str, Any]) -> None:
        with self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO runs VALUES (?, ?, ?, ?, ?)",
                (run_id, system, mode, config.digest(), json.dumps(report, sort_keys=True)),
            )

    def get(self, run_id: str) -> dict[str, Any]:
        row = self.db.execute("SELECT report FROM runs WHERE run_id = ?", (run_id,)).fetchone()
        if row is None:
            raise KeyError(run_id)
        report: dict[str, Any] = json.loads(row[0])
        return report

    def run_ids(self) -> list[str]:
        return [r[0] for r in self.db.execute("SELECT run_id FROM runs ORDER BY rowid")]

    def compare(self, left: str, right: str) -> dict[str, tuple[Any, Any]]:
        """Fields that differ between two runs."""
        a, b = self.get(left), self.get(right)
        return {k: (a.get(k), b.get(k)) for k in sorted(a.keys() | b.keys()) if a.get(k) != b.get(k)}

    def close(self) -> None:
        self.db.close()
