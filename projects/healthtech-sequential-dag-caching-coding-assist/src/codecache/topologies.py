"""The checkpointed pipeline: ingest, redact, lookup, code, verify, emit.

Every stage writes its output to a journal before the next one starts. After a crash the cache and the
controller are rebuilt by replaying the journal, and unfinished requests carry on from their last stage.
"""

import hashlib
import json
import sqlite3
from collections.abc import Callable

from codecache import config
from codecache.catalogue import valid_for
from codecache.concepts.cache import Policy, ThresholdPolicy
from codecache.concepts.deid import ResidualIdentifier, deidentify
from codecache.concepts.surplus import BudgetPolicy
from codecache.domain import JSON, Array, Decision, Request, Result, Source
from codecache.providers import Coder, CoderError
from codecache.telemetry import Telemetry
from codecache.tracking import Economics

STAGES = ("ingest", "redact", "lookup", "code", "verify", "emit")


class JournalError(RuntimeError):
    """The journal does not replay to the recorded decisions."""


def build_policy(innovation_enabled: bool) -> Policy:
    return BudgetPolicy() if innovation_enabled else ThresholdPolicy()


def reference(hospital: str, request_id: str) -> str:
    return hashlib.sha256(f"{config.SEED}|{hospital}|{request_id}".encode()).hexdigest()[:24]


class Pipeline:
    def __init__(
        self,
        database: str,
        coder: Coder,
        embed: Callable[[str], Array],
        innovation_enabled: bool = True,
        code_set: str = "2026.1",
        telemetry: Telemetry | None = None,
        after_stage: Callable[[str], None] | None = None,
    ) -> None:
        self._db = sqlite3.connect(database, isolation_level=None)
        # Safe if the process dies. A power cut may lose the last few stages, never the order of them.
        self._db.executescript(
            "PRAGMA journal_mode = WAL; PRAGMA synchronous = NORMAL;"
            "CREATE TABLE IF NOT EXISTS settings (name TEXT PRIMARY KEY, value TEXT);"
            "CREATE TABLE IF NOT EXISTS requests (seq INTEGER PRIMARY KEY, ref TEXT UNIQUE, hospital TEXT, "
            "code_set TEXT);"
            "CREATE TABLE IF NOT EXISTS stages (ref TEXT, stage TEXT, output TEXT, PRIMARY KEY (ref, stage));"
        )
        self._check_setting("innovation_enabled", str(innovation_enabled))
        self._coder, self._embed, self._code_set = coder, embed, code_set
        self._enabled = innovation_enabled
        self._telemetry, self._after_stage = telemetry, after_stage
        self._policies: dict[tuple[str, str], Policy] = {}
        self.economics = Economics(self._db)
        self._interrupted = False
        self._replay()

    def _check_setting(self, name: str, value: str) -> None:
        self._db.execute("INSERT OR IGNORE INTO settings VALUES (?, ?)", (name, value))
        kept = self._db.execute("SELECT value FROM settings WHERE name = ?", (name,)).fetchone()[0]
        if kept != value:
            raise JournalError(f"journal was written with {name}={kept}")

    def policy(self, hospital: str, code_set: str | None = None) -> Policy:
        """One cache and one budget per hospital and code-set version."""
        scope = (hospital, code_set or self._code_set)
        if scope not in self._policies:
            self._policies[scope] = build_policy(self._enabled)
        return self._policies[scope]

    # Journal

    def _saved(self, ref: str, stage: str) -> JSON | None:
        query = "SELECT output FROM stages WHERE ref = ? AND stage = ?"
        row = self._db.execute(query, (ref, stage)).fetchone()
        return None if row is None else dict(json.loads(row[0]))

    def _save(self, ref: str, stage: str, output: JSON) -> JSON:
        self._db.execute("INSERT INTO stages VALUES (?, ?, ?)", (ref, stage, json.dumps(output)))
        if self._after_stage:
            self._after_stage(stage)
        return output

    def _replay(self) -> None:
        # The order in which requests reached the cache, which is the order of their redact stage.
        rows = self._db.execute(
            "SELECT ref, hospital, code_set, output FROM requests JOIN stages USING (ref) "
            "WHERE stage = 'redact' ORDER BY stages.rowid"
        ).fetchall()
        for ref, hospital, code_set, output in rows:
            self._finish(ref, hospital, code_set, json.loads(output))

    # Stages

    def handle(self, request: Request) -> Result:
        if self._interrupted:
            raise JournalError("an earlier request was interrupted; reopen the pipeline to resume")
        ref = reference(request.hospital, request.request_id)
        try:
            redacted: JSON = {"text": deidentify(request.note, request.patient_name)}
        except ResidualIdentifier as error:
            redacted = {"refused": str(error)}
        done = self._saved(ref, "emit")
        if done is not None:
            if self._saved(ref, "redact") != redacted:
                raise ValueError("request id was already used for another note")
            return Result.model_validate(done)
        self._interrupted = True
        if self._db.execute("SELECT 1 FROM requests WHERE ref = ?", (ref,)).fetchone() is None:
            self._db.execute(
                "INSERT INTO requests (ref, hospital, code_set) VALUES (?, ?, ?)",
                (ref, request.hospital, self._code_set),
            )
            self._save(ref, "ingest", {"characters": len(request.note)})
        self._save(ref, "redact", redacted)
        query = "SELECT code_set FROM requests WHERE ref = ?"
        code_set = str(self._db.execute(query, (ref,)).fetchone()[0])
        result = self._finish(ref, request.hospital, code_set, redacted)
        self._interrupted = False
        return result

    def _finish(self, ref: str, hospital: str, code_set: str, redacted: JSON) -> Result:
        """Stages after redaction. Finished stages are read back, but the cache always relearns."""
        if not redacted.get("text"):
            return self._emit(ref, hospital, None, None, redacted.get("refused", "note is empty"))
        text = redacted["text"]
        vector = self._embed(text)
        policy = self.policy(hospital, code_set)
        decision = policy.decide(ref, text, vector)
        looked = self._saved(ref, "lookup") or self._save(ref, "lookup", decision.model_dump())
        if Decision.model_validate(looked) != decision:
            raise JournalError(f"request {ref} replays to a different decision")
        coded = self._saved(ref, "code") or self._save(ref, "code", self._code(decision, text))
        fresh, answer = coded["fresh"], coded["answer"]
        checked = self._saved(ref, "verify") or self._save(
            ref, "verify", {"valid": answer is not None and valid_for(answer, text)}
        )
        policy.learn(decision, text, vector, fresh if checked["valid"] else None)
        reason = coded.get("reason") if answer is None else "answer failed verification"
        return self._emit(ref, hospital, decision, coded, None if checked["valid"] else reason)

    def _code(self, decision: Decision, text: str) -> JSON:
        if decision.route == "hit":
            return {"answer": decision.cached, "fresh": None, "calls": 0, "characters": 0}
        for attempt in range(1, config.CODER_ATTEMPTS + 1):
            try:
                fresh = self._coder.code(text)
            except CoderError:
                continue
            spent = {"calls": attempt, "characters": len(text)}
            return {"answer": fresh, "fresh": fresh, "reason": "coder could not decide", **spent}
        return {
            "answer": None,
            "fresh": None,
            "reason": "coder unavailable",
            "calls": config.CODER_ATTEMPTS,
            "characters": len(text),
        }

    def _emit(
        self, ref: str, hospital: str, decision: Decision | None, coded: JSON | None, refused: str | None
    ) -> Result:
        saved = self._saved(ref, "emit")
        if saved is not None:
            return Result.model_validate(saved)
        if refused is None and decision is not None and coded is not None:
            source: Source = "cache" if decision.route == "hit" else "coder"
            result = Result(request_ref=ref, code=coded["answer"], source=source)
        else:
            result = Result(request_ref=ref, code=None, source="human", reason=refused)
        # The result and its cost are written together, so a crash cannot leave one without the other.
        self._db.execute("BEGIN")
        self.economics.record(ref, hospital, decision, coded)
        self._db.execute("INSERT INTO stages VALUES (?, 'emit', ?)", (ref, result.model_dump_json()))
        self._db.execute("COMMIT")
        if self._telemetry:
            self._telemetry.write(ref, decision, coded, result)
        if self._after_stage:
            self._after_stage("emit")
        return result

    def close(self) -> None:
        self._db.close()
