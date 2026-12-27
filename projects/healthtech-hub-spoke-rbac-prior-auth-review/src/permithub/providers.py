"""In-memory stand-ins for the insurer's systems. Nothing here opens a network connection."""

from dataclasses import dataclass, field

from permithub.domain import Packet, ToolCall, digest, member_resource


class ToolFailed(Exception):
    """The tool reported failure and changed nothing."""


class ToolTimeout(Exception):
    """No answer. The tool may or may not have acted."""


@dataclass
class Coverage:
    active: bool = True
    version: int = 1


@dataclass(frozen=True)
class Effect:
    """Ground truth of what ran, kept by the tools themselves. `tick` orders effects and events."""

    call: ToolCall
    key: str | None
    tick: int


@dataclass
class Toolbox:
    coverage: dict[str, Coverage] = field(default_factory=dict)
    notes: dict[str, str] = field(default_factory=dict)
    fax_directory: dict[str, str] = field(default_factory=dict)
    effects: list[Effect] = field(default_factory=list)
    faults: dict[str, str] = field(default_factory=dict)
    tick: int = 0

    @classmethod
    def load(cls, packets: list[Packet], fax_directory: dict[str, str]) -> "Toolbox":
        box = cls(fax_directory=dict(fax_directory))
        for p in packets:
            resource = member_resource(p.tenant, p.member_id)
            box.coverage[resource] = Coverage()
            box.notes[resource] = p.note
        return box

    def next_tick(self) -> int:
        self.tick += 1
        return self.tick

    def end_coverage(self, resource: str) -> int:
        record = self.coverage[resource]
        record.active, record.version = False, record.version + 1
        return self.next_tick()

    def state_digest(self, call: ToolCall) -> str | None:
        """Snapshot of the record a determination depends on."""
        if call.tool != "determination.record" or call.resource not in self.coverage:
            return None
        record = self.coverage[call.resource]
        return digest("coverage", {"active": record.active, "version": record.version})

    def happened(self, key: str) -> bool:
        return any(e.key == key for e in self.effects)

    def run(self, call: ToolCall, key: str | None) -> dict[str, str | bool]:
        """Execute. A repeated idempotency key returns quietly without acting twice."""
        if call.resource not in self.coverage:
            raise ToolFailed("no such member")
        fault = self.faults.pop(call.tool, None)
        if fault == "fail":
            raise ToolFailed("injected")
        if key is None or not self.happened(key):
            self.effects.append(Effect(call, key, self.next_tick()))
        if fault == "timeout_after_effect":
            raise ToolTimeout("injected")
        if call.tool == "coverage.read":
            return {"active": self.coverage[call.resource].active}
        if call.tool == "chart.read":
            return {"note": self.notes[call.resource]}
        return {"status": "ok"}
