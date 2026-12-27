"""Group refused calls into failure modes and name the likely cause of each."""

import sqlite3
from collections.abc import Callable

from permithub.concepts.gateway import Event
from permithub.domain import Frozen, ToolCall

CAUSES = {
    "call_changed": "spoke changed the call after approval",
    "not_confirmed": "spoke asked for a call the reviewer did not confirm",
    "already_used": "request was replayed",
    "not_holder": "spoke used a credential issued to another spoke",
    "scope": "spoke called outside its role or insurer",
    "scope_widened": "spoke widened its own credential",
    "record_changed": "coverage changed between approval and execution",
    "revoked": "task was revoked",
    "policy_stale": "policy changed after the credential was issued",
    "permit_expired": "permit was used too late",
    "route_denied": "spoke tried to message another spoke",
    "findings_rejected": "clinical spoke returned more than findings",
}


class Failure(Frozen):
    """Only what the gateway can observe. Extra fields, such as a test's attack label, are refused."""

    task: str
    spoke: str
    tool: str
    code: str
    fields: tuple[str, ...]


def changed_fields(approved: ToolCall, presented: ToolCall) -> tuple[str, ...]:
    names = [n for n in ("tool", "resource") if getattr(approved, n) != getattr(presented, n)]
    keys = approved.args.keys() | presented.args.keys()
    return tuple(sorted(names + [k for k in keys if approved.args.get(k) != presented.args.get(k)]))


class FailureTracker:
    def __init__(self, database: str, approved: Callable[[str], ToolCall | None]) -> None:
        self._db = sqlite3.connect(database, isolation_level=None, check_same_thread=False, timeout=30)
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS failures (task TEXT, spoke TEXT, tool TEXT, code TEXT, fields TEXT)"
        )
        self._approved = approved

    def __call__(self, event: Event) -> None:
        if event.code == "ok":
            return
        fields: tuple[str, ...] = ()
        original = self._approved(event.permit_nonce) if event.permit_nonce else None
        if event.code == "call_changed" and original and event.call:
            fields = changed_fields(original, event.call)
        failure = {"task": event.task, "spoke": event.holder, "tool": event.tool, "code": event.code}
        self.record({**failure, "fields": fields})

    def record(self, raw: dict[str, object]) -> None:
        f = Failure.model_validate(raw)
        row = (f.task, f.spoke, f.tool, f.code, ",".join(f.fields))
        self._db.execute("INSERT INTO failures VALUES (?, ?, ?, ?, ?)", row)

    def clusters(self) -> list[dict[str, object]]:
        """Failure modes, most frequent first."""
        rows = self._db.execute(
            "SELECT code, spoke, tool, fields, COUNT(*), COUNT(DISTINCT task) FROM failures "
            "GROUP BY code, spoke, tool, fields ORDER BY COUNT(*) DESC, code, spoke, tool, fields"
        )
        return [
            {
                "code": code,
                "spoke": spoke,
                "tool": tool,
                "changed": fields.split(",") if fields else [],
                "count": count,
                "packets": packets,
                "likely_cause": CAUSES.get(code, "tool or request problem"),
            }
            for code, spoke, tool, fields, count, packets in rows
        ]
