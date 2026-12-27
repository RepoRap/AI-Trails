"""The only path to a tool. Checks every request, uses permits up, and keeps a signed log."""

import json
import sqlite3
import threading
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from permithub.concepts.credentials import Directory, Signer, check_scope
from permithub.concepts.permits import Permit, Request, authenticate, check_current, match_permit
from permithub.config import Settings
from permithub.domain import Denied, ToolCall, call_digest, check_policy, digest, parse_call
from permithub.providers import Toolbox, ToolFailed, ToolTimeout

GATEWAY = "gateway"
SCHEMA = """
CREATE TABLE IF NOT EXISTS policy (id INTEGER PRIMARY KEY CHECK (id = 1), version INTEGER NOT NULL);
INSERT OR IGNORE INTO policy VALUES (1, 1);
CREATE TABLE IF NOT EXISTS epochs (task TEXT PRIMARY KEY, epoch INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS used (number TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS pending (number TEXT PRIMARY KEY, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS receipts (seq INTEGER PRIMARY KEY, body TEXT NOT NULL, signature TEXT NOT NULL);
"""


@dataclass(frozen=True)
class Result:
    outcome: str  # ok, failed or unknown
    key: str | None
    value: dict[str, str | bool]


@dataclass(frozen=True)
class Event:
    """One gateway decision, as seen by tracking and telemetry."""

    task: str
    holder: str
    tool: str
    code: str
    permit_nonce: str | None
    call: ToolCall | None


class Gateway:
    def __init__(
        self,
        database: str,
        signer: Signer,
        directory: Directory,
        audience: str,
        toolbox: Toolbox,
        settings: Settings,
        clock: Callable[[], int],
        observe: Callable[[Event], None],
    ) -> None:
        self._db = sqlite3.connect(database, isolation_level=None, check_same_thread=False, timeout=30)
        self._db.executescript(SCHEMA)
        # One lock held from the final checks to the end of the tool call, so nothing can be revoked or
        # changed in between. It serializes this process; per-task locks would be the next step.
        self._lock = threading.RLock()
        self._signer, self._directory, self._audience = signer, directory, audience
        self._toolbox, self._settings, self._clock, self._observe = toolbox, settings, clock, observe

    # Live state, also read by the approval server.

    def policy_version(self) -> int:
        with self._lock:
            return int(self._db.execute("SELECT version FROM policy").fetchone()[0])

    def epoch(self, task: str) -> int:
        with self._lock:
            row = self._db.execute("SELECT epoch FROM epochs WHERE task = ?", (task,)).fetchone()
            return int(row[0]) if row else 0

    def state_digest(self, call: ToolCall) -> str | None:
        return self._toolbox.state_digest(call)

    def change_policy(self) -> None:
        with self._lock:
            self._db.execute("UPDATE policy SET version = version + 1")

    def revoke(self, task: str) -> None:
        with self._lock:
            self._db.execute(
                "INSERT INTO epochs VALUES (?, 1) ON CONFLICT (task) DO UPDATE SET epoch = epoch + 1", (task,)
            )

    # Execution.

    def execute(self, request: Request) -> Result:
        call: ToolCall | None = None
        permit: Permit | None = None
        task = request.chain[-1].link.task if request.chain else "none"
        try:
            link = authenticate(request, self._directory, self._audience)
            call = parse_call(request.call)
            check_scope(call, link)
            check_policy(call, self._toolbox.fax_directory)
            if self._settings.innovation_enabled:
                permit = match_permit(request.permit, request, call, self._directory)
            with self._lock:
                now = self._clock()
                check_current(link, self, now)
                key = request.number if self._settings.request_number else None
                if permit is not None:
                    if now >= permit.expires_at:
                        raise Denied("permit_expired")
                    if permit.state_digest != self.state_digest(call):
                        raise Denied("record_changed")
                    key = permit.nonce
                entry = key or f"unkeyed-{request.number}-{self._sequence()}"
                self._commit(entry, key, link.task, request.holder, call)
                result = self._run(entry, key, call)
        except Denied as denial:
            nonce = request.permit.permit.nonce if request.permit else None
            tool = call.tool if call else "unparsed"
            self._observe(Event(task, request.holder, tool, denial.code, nonce, call))
            raise
        self._observe(Event(task, request.holder, call.tool, result.outcome, key, call))
        return result

    def _commit(self, entry: str, key: str | None, task: str, holder: str, call: ToolCall) -> None:
        """Use up the number and record the intent together, before the tool is touched."""
        body = {"task": task, "holder": holder, "tool": call.tool, "call_digest": call_digest(call)}
        self._db.execute("BEGIN IMMEDIATE")
        try:
            if key is not None:
                self._db.execute("INSERT INTO used VALUES (?)", (key,))
            self._db.execute("INSERT INTO pending VALUES (?, ?)", (entry, json.dumps(body)))
        except sqlite3.IntegrityError:
            self._db.execute("ROLLBACK")
            raise Denied("already_used") from None
        self._db.execute("COMMIT")

    def _run(self, entry: str, key: str | None, call: ToolCall) -> Result:
        try:
            value = self._toolbox.run(call, key)
        except ToolFailed:
            result = Result("failed", key, {})
        except ToolTimeout:
            result = Result("unknown", key, {})
        else:
            result = Result("ok", key, value)
        self._receipt(entry, result.outcome)
        return result

    def reconcile(self, key: str | None) -> bool:
        """Did a timed-out call take effect? Without a key there is no way to ask."""
        return key is not None and self._toolbox.happened(key)

    def has_receipt(self, task: str, wanted: str) -> bool:
        """Did exactly this call run for this task? Lets the hub notice a swapped call afterwards."""
        rows = self._db.execute("SELECT body FROM receipts ORDER BY seq DESC")
        return any(
            (b["task"], b["call_digest"], b["outcome"]) == (task, wanted, "ok")
            for b in (json.loads(r[0]) for r in rows)
        )

    # Signed log.

    def _sequence(self) -> int:
        return int(self._db.execute("SELECT COALESCE(MAX(seq), 0) FROM receipts").fetchone()[0])

    def _receipt(self, entry: str, outcome: str) -> None:
        self._db.execute("BEGIN IMMEDIATE")
        intent = json.loads(
            self._db.execute("SELECT body FROM pending WHERE number = ?", (entry,)).fetchone()[0]
        )
        last = self._db.execute(
            "SELECT seq, body, signature FROM receipts ORDER BY seq DESC LIMIT 1"
        ).fetchone()
        seq = last[0] + 1 if last else 1
        body: dict[str, Any] = {
            **intent,
            "seq": seq,
            "number": entry,
            "outcome": outcome,
            "previous": digest("receipt", [last[1], last[2]]) if last else None,
        }
        signature = self._signer.sign("receipt", body).hex()
        self._db.execute(
            "INSERT INTO receipts VALUES (?, ?, ?)", (seq, json.dumps(body, sort_keys=True), signature)
        )
        self._db.execute("DELETE FROM pending WHERE number = ?", (entry,))
        self._db.execute("COMMIT")

    def recover(self) -> int:
        """After a crash, sign an `unknown` receipt for each call that started and never finished."""
        with self._lock:
            entries = [r[0] for r in self._db.execute("SELECT number FROM pending ORDER BY rowid")]
            for entry in entries:
                self._receipt(entry, "unknown")
            return len(entries)

    def verify_log(self) -> int:
        """Return the number of receipts, or raise if any was edited, removed or reordered.

        Receipts cut from the end cannot be detected without an external copy of the latest one.
        """
        previous, count = None, 0
        for seq, text, signature in self._db.execute("SELECT * FROM receipts ORDER BY seq"):
            count += 1
            body = json.loads(text)
            genuine = self._directory.verify(GATEWAY, "receipt", body, bytes.fromhex(signature))
            if not genuine or seq != count or body["seq"] != count or body["previous"] != previous:
                raise Denied("log_tampered", f"receipt {seq}")
            previous = digest("receipt", [text, signature])
        return count
