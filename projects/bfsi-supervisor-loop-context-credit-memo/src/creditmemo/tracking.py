"""T3: keeps every measured setting and finds the ones that nothing else beats on all goals."""

import json
import sqlite3
from typing import NamedTuple

SCHEMA = """
CREATE TABLE IF NOT EXISTS points(
  arm TEXT NOT NULL, mode TEXT NOT NULL, split TEXT NOT NULL,
  harm REAL NOT NULL, unaided REAL NOT NULL, asked REAL NOT NULL, PRIMARY KEY(arm, mode, split));
"""


class Point(NamedTuple):
    arm: str
    mode: str
    harm: float  # lower is better
    unaided: float  # higher is better
    asked: float  # lower is better

    def beats(self, other: "Point") -> bool:
        mine = (self.harm, -self.unaided, self.asked)
        theirs = (other.harm, -other.unaided, other.asked)
        return mine != theirs and all(a <= b for a, b in zip(mine, theirs, strict=True))


class Frontier:
    def __init__(self, path: str = ":memory:") -> None:
        self._db = sqlite3.connect(path, isolation_level=None)
        self._db.executescript(SCHEMA)

    def record(self, split: str, point: Point) -> None:
        row = (point.arm, point.mode, split, point.harm, point.unaided, point.asked)
        self._db.execute("INSERT OR REPLACE INTO points VALUES (?, ?, ?, ?, ?, ?)", row)

    def points(self, split: str) -> list[Point]:
        query = "SELECT arm, mode, harm, unaided, asked FROM points WHERE split = ? ORDER BY arm, mode"
        return [Point(*row) for row in self._db.execute(query, (split,))]

    def best(self, split: str) -> list[Point]:
        """Points that no other point beats."""
        points = self.points(split)
        return [p for p in points if not any(q.beats(p) for q in points)]

    def choose_mode(self, arm: str, split: str = "validation") -> str:
        """Least harm, rounded to a whole percent, then most work done without asking."""
        if split == "test":
            raise PermissionError("settings may not be chosen on test results")
        rivals = [p for p in self.points(split) if p.arm == arm]
        return min(rivals, key=lambda p: (round(p.harm, 2), -p.unaided, p.mode)).mode

    def dump(self, split: str) -> str:
        best = set(self.best(split))
        return json.dumps(
            [{**p._asdict(), "on_frontier": p in best} for p in self.points(split)],
            indent=1,
        )
