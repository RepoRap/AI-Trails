"""Blackboard and supervisor: agents react to changes until nothing changes, or someone is asked."""

import json
import sqlite3
from collections.abc import Callable
from typing import Any, NamedTuple

from creditmemo.config import MAX_ROUNDS

SCHEMA = """
CREATE TABLE IF NOT EXISTS board(
  request_id TEXT NOT NULL, version INTEGER NOT NULL, key TEXT NOT NULL, agent TEXT NOT NULL,
  value TEXT NOT NULL, PRIMARY KEY(request_id, version));
"""


class StaleWrite(RuntimeError):
    """An agent wrote using something that has changed since it looked."""


class Board:
    """Shared entries. Every write gets a new version and is kept."""

    def __init__(self, db: sqlite3.Connection, request_id: str) -> None:
        self._db = db
        self._request = request_id
        self._entries: dict[str, tuple[int, Any]] = {}
        self._version = 0
        db.executescript(SCHEMA)

    def read(self, *keys: str) -> tuple[dict[str, Any], dict[str, int]]:
        """Values and the versions they were read at. Missing entries read as None at version 0."""
        found = {k: self._entries.get(k, (0, None)) for k in keys}
        return {k: v for k, (_, v) in found.items()}, {k: n for k, (n, _) in found.items()}

    def write(self, agent: str, key: str, value: Any, seen: dict[str, int]) -> None:
        for name, version in seen.items():
            if self._entries.get(name, (0, None))[0] != version:
                raise StaleWrite(f"{agent} used an old {name}")
        self._version += 1
        self._entries[key] = (self._version, value)
        row = (
            self._request,
            self._version,
            key,
            agent,
            json.dumps(value, default=str, sort_keys=True),
        )
        self._db.execute("INSERT INTO board VALUES (?, ?, ?, ?, ?)", row)

    def digest(self) -> str:
        """What the board says, ignoring version numbers."""
        return json.dumps(
            {k: v for k, (_, v) in sorted(self._entries.items())},
            default=str,
            sort_keys=True,
        )


class Agent(NamedTuple):
    name: str
    needs: tuple[str, ...]
    writes: str
    act: Callable[[dict[str, Any]], Any]


class LoopResult(NamedTuple):
    ended: str
    rounds: int


def supervise(board: Board, agents: list[Agent], max_rounds: int = MAX_ROUNDS) -> LoopResult:
    """Run the first agent whose inputs changed, until agreement, a repeated state or the round limit."""
    acted_on: dict[str, dict[str, int]] = {}
    states = {board.digest()}
    for round_number in range(max_rounds):
        for agent in agents:
            values, versions = board.read(*agent.needs)
            if all(versions.values()) and acted_on.get(agent.name) != versions:
                break
        else:
            return LoopResult("agreed", round_number)
        acted_on[agent.name] = versions
        result = agent.act(values)
        current = board.read(agent.writes)
        if result == current[0][agent.writes] and current[1][agent.writes]:
            continue
        board.write(agent.name, agent.writes, result, versions)
        state = board.digest()
        if state in states:
            return LoopResult("repeated state", round_number + 1)
        states.add(state)
    return LoopResult("round limit", max_rounds)
