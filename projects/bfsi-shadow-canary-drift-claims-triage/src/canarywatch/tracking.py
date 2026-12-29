"""Lineage and freshness of the claims behind each monitor (SQLite)."""

import sqlite3
from collections.abc import Iterable

from canarywatch import config
from canarywatch.domain import FEATURE_VERSION, Frozen


class LineageError(RuntimeError):
    """The calibration claims cannot back a monitor."""


class Dataset(Frozen):
    name: str
    role: str
    sha256: str
    claims: int
    newest_day: int
    feature_version: str = FEATURE_VERSION


class LineageTracker:
    def __init__(self, database: str) -> None:
        self._db = sqlite3.connect(database, isolation_level=None)
        self._db.executescript(
            "CREATE TABLE IF NOT EXISTS datasets (name TEXT PRIMARY KEY, role TEXT, sha256 TEXT, "
            "claims INTEGER, newest_day INTEGER, feature_version TEXT);"
            "CREATE TABLE IF NOT EXISTS members (dataset TEXT, ref TEXT, PRIMARY KEY (dataset, ref));"
            "CREATE TABLE IF NOT EXISTS monitors (id INTEGER PRIMARY KEY, calibration TEXT, training TEXT, "
            "started_day INTEGER, alarmed_at INTEGER, suspects TEXT);"
        )

    def register(self, dataset: Dataset, refs: Iterable[str]) -> None:
        known = self._get(dataset.name)
        if known is not None:
            if known != dataset:
                raise LineageError(f"{dataset.name} is already registered with different contents")
            return
        values = dataset.model_dump()
        self._db.execute("BEGIN")
        self._db.execute(
            "INSERT INTO datasets VALUES (:name, :role, :sha256, :claims, :newest_day, :feature_version)",
            values,
        )
        self._db.executemany("INSERT INTO members VALUES (?, ?)", [(dataset.name, r) for r in refs])
        self._db.execute("COMMIT")

    def _get(self, name: str) -> Dataset | None:
        row = self._db.execute("SELECT * FROM datasets WHERE name = ?", (name,)).fetchone()
        return Dataset(**dict(zip(Dataset.model_fields, row, strict=True))) if row else None

    def start_monitor(self, calibration: str, training: str, day: int) -> int:
        """Check the calibration claims, then record which data the monitor rests on."""
        found, trained = self._get(calibration), self._get(training)
        if found is None or trained is None:
            raise LineageError("calibration or training data is not registered")
        age = day - found.newest_day
        if not 0 <= age <= config.MAX_CALIBRATION_AGE_DAYS:
            raise LineageError(f"calibration claims are {age} days old")
        if found.feature_version != FEATURE_VERSION:
            raise LineageError("calibration claims use another feature version")
        if self.shared(calibration, training):
            raise LineageError("calibration and training claims overlap")
        cursor = self._db.execute(
            "INSERT INTO monitors (calibration, training, started_day) VALUES (?, ?, ?)",
            (calibration, training, day),
        )
        return int(cursor.lastrowid or 0)

    def shared(self, first: str, second: str) -> int:
        query = "SELECT COUNT(*) FROM members a JOIN members b USING (ref) WHERE a.dataset=? AND b.dataset=?"
        return int(self._db.execute(query, (first, second)).fetchone()[0])

    def contains(self, dataset: str, ref: str) -> bool:
        query = "SELECT 1 FROM members WHERE dataset = ? AND ref = ?"
        return self._db.execute(query, (dataset, ref)).fetchone() is not None

    def record_alarm(self, monitor: int, claim: int, suspects: tuple[str, ...]) -> None:
        self._db.execute(
            "UPDATE monitors SET alarmed_at = ?, suspects = ? WHERE id = ?",
            (claim, ",".join(suspects), monitor),
        )

    def report(self) -> list[dict[str, object]]:
        rows = self._db.execute(
            "SELECT m.id, m.calibration, d.sha256, d.claims, m.started_day - d.newest_day, m.training, "
            "m.alarmed_at, m.suspects FROM monitors m JOIN datasets d ON d.name = m.calibration ORDER BY m.id"
        )
        names = ("monitor", "calibration", "sha256", "claims", "age_days", "training", "alarm_at", "suspects")
        return [dict(zip(names, row, strict=True)) for row in rows]
