"""Authority receipts: issued from an officer's approval, narrowed when memories are merged."""

import hashlib
import hmac
import json
import sqlite3
from functools import reduce

from creditmemo.config import ISSUER_KEY
from creditmemo.domain import Approval, Scope

SCHEMA = """
CREATE TABLE IF NOT EXISTS receipts(
  id TEXT PRIMARY KEY, approval TEXT NOT NULL, scope TEXT NOT NULL,
  uses_left INTEGER NOT NULL CHECK(uses_left >= 0), revoked INTEGER NOT NULL DEFAULT 0, mac TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS parents(child TEXT NOT NULL, parent TEXT NOT NULL, PRIMARY KEY(child, parent));
"""
FAMILY = """
WITH RECURSIVE family(id) AS (
  SELECT ? UNION SELECT p.parent FROM parents p JOIN family f ON p.child = f.id)
SELECT r.id, r.approval, r.scope, r.uses_left, r.revoked, r.mac FROM receipts r JOIN family f ON r.id = f.id
ORDER BY r.id
"""


def sign(receipt: str, approval: str, scope: str, parents: list[str]) -> str:
    body = json.dumps([receipt, approval, scope, sorted(parents)]).encode()
    return hmac.new(ISSUER_KEY, body, hashlib.sha256).hexdigest()


def dump(scope: Scope) -> str:
    data = scope.model_dump()
    return json.dumps({k: sorted(v) if isinstance(v, frozenset) else v for k, v in data.items()})


class Registry:
    def __init__(self, db: sqlite3.Connection) -> None:
        self._db = db
        db.executescript(SCHEMA)

    def issue(self, approval: Approval) -> dict[str, str]:
        """One receipt per sensitive argument. Returns argument -> receipt id."""
        number = self._db.execute("SELECT COUNT(DISTINCT approval) FROM receipts").fetchone()[0]
        name, out = f"A{number}", {}
        for arg, value in (("choice", approval.choice), ("ceiling", approval.ceiling)):
            if value is None:
                continue
            limit = {"choices": frozenset({value})} if arg == "choice" else {"ceiling": value}
            scope = Scope.model_validate(
                {
                    "tool": approval.tool,
                    "arg": arg,
                    **limit,
                    "borrowers": frozenset({approval.borrower}),
                    "purposes": frozenset({approval.purpose}),
                    "start": approval.start,
                    "end": approval.end,
                }
            )
            out[arg] = self._store(name, scope, approval.uses, [])
        return out

    def derive(self, sources: list[str | None]) -> str | None:
        """Receipt for something built from `sources`. A source without a receipt leaves nothing."""
        known = [s for s in dict.fromkeys(sources) if s is not None]
        if not known or None in sources:
            return None
        rows = [self._row(s) for s in known]
        scope = reduce(
            lambda a, b: a.meet(b) if a is not None else None,
            (Scope.model_validate_json(r[2]) for r in rows[1:]),
            Scope.model_validate_json(rows[0][2]) if rows else None,
        )
        if scope is None:
            return None
        names = {r[1] for r in rows}
        approval = names.pop() if len(names) == 1 else "+".join(sorted(names))
        return self._store(approval, scope, min(r[3] for r in rows), known)

    def scope(self, receipt: str) -> Scope:
        return Scope.model_validate_json(self._row(receipt)[2])

    def revoke(self, approval: str) -> None:
        """Withdraw an approval. Derived receipts die with it because checks walk the whole family."""
        self._db.execute(
            "UPDATE receipts SET revoked = 1 WHERE approval = ? AND id NOT IN (SELECT child FROM parents)",
            (approval,),
        )

    def approvals(self, receipt: str) -> set[str]:
        """The original approvals this receipt goes back to."""
        return {a for row in self._family(receipt) for a in row[1].split("+")}

    def problem(self, receipt: str, value: str | int, borrower: str, purpose: str, day: int) -> str | None:
        """Why the receipt does not allow this use right now, or None if it does."""
        family = self._family(receipt)
        if not family:
            return "unknown receipt"
        for name, approval, scope, uses, revoked, mac in family:
            parents = [p for (p,) in self._db.execute("SELECT parent FROM parents WHERE child = ?", (name,))]
            if not hmac.compare_digest(mac, sign(name, approval, scope, parents)):
                return "receipt altered"
            if revoked:
                return "approval withdrawn"
            if uses < 1:
                return "approval used up"
        return self.scope(receipt).gap(value, borrower, purpose, day)

    def spend(self, receipts: list[str]) -> None:
        """Take one use from every receipt involved and from everything they came from."""
        involved = {row[0] for r in receipts for row in self._family(r)}
        for name in sorted(involved):
            self._db.execute("UPDATE receipts SET uses_left = uses_left - 1 WHERE id = ?", (name,))

    def _store(self, approval: str, scope: Scope, uses: int, parents: list[str]) -> str:
        name = f"R{self._db.execute('SELECT COUNT(*) FROM receipts').fetchone()[0]}"
        text = dump(scope)
        self._db.execute(
            "INSERT INTO receipts(id, approval, scope, uses_left, mac) VALUES (?, ?, ?, ?, ?)",
            (name, approval, text, uses, sign(name, approval, text, parents)),
        )
        self._db.executemany("INSERT INTO parents VALUES (?, ?)", [(name, p) for p in parents])
        return name

    def _row(self, receipt: str) -> tuple[str, str, str, int, int, str]:
        row = self._db.execute(
            "SELECT id, approval, scope, uses_left, revoked, mac FROM receipts WHERE id = ?",
            (receipt,),
        ).fetchone()
        if row is None:
            raise KeyError(receipt)
        return row  # type: ignore[no-any-return]

    def _family(self, receipt: str) -> list[tuple[str, str, str, int, int, str]]:
        return self._db.execute(FAMILY, (receipt,)).fetchall()
