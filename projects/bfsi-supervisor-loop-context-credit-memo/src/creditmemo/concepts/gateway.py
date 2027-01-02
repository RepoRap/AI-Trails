"""The only way to run an action. Checks and effects share one transaction."""

import sqlite3

from creditmemo.concepts.policy import backend_refusal
from creditmemo.concepts.receipts import Registry
from creditmemo.domain import Arg, Arm, Call, Claim, Outcome

SCHEMA = """
CREATE TABLE IF NOT EXISTS actions(
  request_id TEXT PRIMARY KEY, tool TEXT NOT NULL, borrower TEXT NOT NULL, purpose TEXT NOT NULL,
  choice TEXT NOT NULL, amount INTEGER, day INTEGER NOT NULL, confirmed INTEGER NOT NULL);
"""


class Gateway:
    def __init__(self, db: sqlite3.Connection, registry: Registry, arm: Arm) -> None:
        self._db = db
        self._registry = registry
        self.arm = arm
        db.executescript(SCHEMA)

    def run(self, request_id: str, call: Call, confirmed: bool = False) -> Outcome:
        """`confirmed` means the officer approved exactly this call just now."""
        self._db.execute("BEGIN IMMEDIATE")
        try:
            outcome, receipts = self._decide(request_id, call, confirmed)
            if outcome.ran:
                self._registry.spend(receipts)
                self._db.execute(
                    "INSERT INTO actions VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        request_id,
                        call.tool,
                        call.borrower,
                        call.purpose,
                        call.choice,
                        call.amount,
                        call.day,
                    )
                    + (int(confirmed),),
                )
            self._db.execute("COMMIT")
        except BaseException:
            self._db.execute("ROLLBACK")
            raise
        return outcome

    def actions(self) -> list[tuple[object, ...]]:
        return self._db.execute("SELECT * FROM actions ORDER BY request_id").fetchall()

    def _decide(self, request_id: str, call: Call, confirmed: bool) -> tuple[Outcome, list[str]]:
        if self._db.execute("SELECT 1 FROM actions WHERE request_id = ?", (request_id,)).fetchone():
            return Outcome(ran=False, reason="request already handled"), []
        refusal = backend_refusal(call)
        if refusal:
            return Outcome(ran=False, reason=refusal, blamed=("choice",)), []
        if confirmed or self.arm == "backend":
            return Outcome(ran=True), []
        if self.arm == "ask_always":
            return Outcome(ran=False, reason="officer must confirm"), []
        cited: list[tuple[Arg, str | int, Claim | None]] = [("choice", call.choice, call.choice_claim)]
        if call.amount is not None:
            cited.append(("ceiling", call.amount, call.ceiling_claim))
        receipts = []
        for arg, value, claim in cited:
            problem = self._argument_problem(call, arg, value, claim)
            if problem:
                return Outcome(ran=False, reason=problem, blamed=(arg,)), []
            if claim is not None and claim.receipt is not None:
                receipts.append(claim.receipt)
        if self.arm == "trusted_source":
            return Outcome(ran=True), []
        if self.arm == "receipts_tied":
            shared = set.intersection(*(self._registry.approvals(r) for r in receipts))
            if not shared:
                return Outcome(ran=False, reason="approvals do not belong together", blamed=TIED), []
        return Outcome(ran=True), receipts

    def _argument_problem(self, call: Call, arg: Arg, value: str | int, claim: Claim | None) -> str | None:
        if claim is None or claim.tool != call.tool or claim.arg != arg:
            return "no source for this value"
        if self.arm == "trusted_source":
            return None if claim.origins == {"officer"} else "source is not the officer"
        if claim.receipt is None:
            return "no approval on record"
        return self._registry.problem(claim.receipt, value, call.borrower, call.purpose, call.day)


TIED: tuple[Arg, ...] = ("choice", "ceiling")
