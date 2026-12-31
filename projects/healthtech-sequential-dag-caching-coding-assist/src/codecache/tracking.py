"""Unit economics and error-budget burn rate (SQLite)."""

import math
import sqlite3

from codecache import config
from codecache.domain import JSON, Decision


def tokens(characters: int) -> int:
    """About four characters to a token, plus the fixed instructions."""
    return config.PROMPT_OVERHEAD_TOKENS + math.ceil(characters / 4)


class Economics:
    """What each request cost, and how fast the error budget is being spent.

    Errors are estimated from audits only. Without audits the burn rate is unknown, and is reported so.
    """

    def __init__(self, db: sqlite3.Connection) -> None:
        self._db = db
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS usage (seq INTEGER PRIMARY KEY, ref TEXT UNIQUE, hospital TEXT, "
            "route TEXT, calls INTEGER, tokens INTEGER, audit_wrong INTEGER)"
        )

    def record(self, ref: str, hospital: str, decision: Decision | None, coded: JSON | None) -> None:
        route, calls, spent, wrong = "refused", 0, 0, None
        if decision is not None and coded is not None:
            route, calls = decision.route, coded["calls"]
            spent = calls * tokens(coded["characters"]) if calls else 0
            if route == "audit" and coded["fresh"] is not None:
                wrong = int(coded["fresh"] != decision.cached)
        self._db.execute(
            "INSERT INTO usage (ref, hospital, route, calls, tokens, audit_wrong) VALUES (?, ?, ?, ?, ?, ?)",
            (ref, hospital, route, calls, spent, wrong),
        )

    def burn_rate(self, hospital: str, last: int | None = None) -> float | None:
        """Estimated wrong answers served, divided by what the budget allows for the same requests."""
        rows = self._db.execute(
            "SELECT route, audit_wrong FROM usage WHERE hospital = ? ORDER BY seq DESC LIMIT ?",
            (hospital, -1 if last is None else last),
        ).fetchall()
        audits = [wrong for route, wrong in rows if route == "audit" and wrong is not None]
        if not audits:
            return None
        served = sum(route == "hit" for route, _ in rows)
        return float(served * sum(audits) / len(audits) / (config.BUDGET * len(rows)))

    def report(self, hospital: str) -> JSON:
        query = "SELECT route, COUNT(*), SUM(calls), SUM(tokens) FROM usage WHERE hospital = ? GROUP BY route"
        rows = {r[0]: r[1:] for r in self._db.execute(query, (hospital,))}
        requests = sum(r[0] for r in rows.values())
        calls, spent = sum(r[1] for r in rows.values()), sum(r[2] for r in rows.values())
        recent, overall = self.burn_rate(hospital, config.BURN_WINDOW), self.burn_rate(hospital)
        return {
            "requests": requests,
            "from_cache": rows.get("hit", (0,))[0],
            "audits": rows.get("audit", (0,))[0],
            "refused": rows.get("refused", (0,))[0],
            "coder_calls": calls,
            "tokens": spent,
            "cost": round(spent / 1000 * config.PRICE_PER_1K_TOKENS, 4),
            "burn_rate": None if overall is None else round(overall, 3),
            "burn_rate_recent": None if recent is None else round(recent, 3),
            # Both must be high: the recent one alone is noisy, the overall one alone reacts late.
            "alert": bool(recent and overall and min(recent, overall) > config.BURN_ALERT),
        }
