"""The hub, its four spokes, and the wiring between them."""

from collections.abc import Callable
from dataclasses import dataclass, field

from permithub.concepts.credentials import (
    Chain,
    Directory,
    Grant,
    Link,
    Signer,
    delegate,
    issue,
    new_nonce,
)
from permithub.concepts.gateway import GATEWAY, Event, Gateway, Result
from permithub.concepts.isolation import admit_findings, extract
from permithub.concepts.permits import AUTHORITY, ApprovalServer, Request, SignedPermit, make_request
from permithub.config import Settings
from permithub.domain import (
    WRITES,
    Decision,
    Denied,
    Packet,
    ToolCall,
    call_digest,
    call_text,
    decide,
    member_resource,
)
from permithub.providers import Toolbox
from permithub.telemetry import Telemetry
from permithub.tracking import FailureTracker

REVIEWER = "reviewer"
HUB = "hub"
AUDIENCE = "https://gateway.payer.example"
ROLES = {
    "eligibility": "coverage.read",
    "clinical": "chart.read",
    "determination": "determination.record",
    "letter": "letter.send",
}
DEMO_SEED = "permithub-demo-keys"


class Clock:
    def __init__(self) -> None:
        self.now = 1_800_000_000

    def __call__(self) -> int:
        return self.now


class World:
    """One deployment: keys, tools, approval server, gateway, tracking."""

    def __init__(
        self,
        settings: Settings,
        toolbox: Toolbox,
        database: str = ":memory:",
        telemetry: Telemetry | None = None,
    ) -> None:
        self.settings, self.toolbox, self.clock = settings, toolbox, Clock()
        names = (REVIEWER, HUB, AUTHORITY, GATEWAY, *ROLES)
        self.signers = {name: Signer(name, DEMO_SEED) for name in names}
        self.directory = Directory({n: s.public() for n, s in self.signers.items()}, {REVIEWER})
        self._sinks: list[Callable[[Event], None]] = [telemetry] if telemetry else []
        self.gateway = Gateway(
            database,
            self.signers[GATEWAY],
            self.directory,
            AUDIENCE,
            toolbox,
            settings,
            self.clock,
            self.observe,
        )
        self.authority = ApprovalServer(
            self.signers[AUTHORITY],
            self.directory,
            AUDIENCE,
            self.gateway,
            settings,
            self.clock,
            toolbox.fax_directory,
        )
        self.tracker = FailureTracker(database, self.authority.approved.get)
        self._sinks.append(self.tracker)

    def observe(self, event: Event) -> None:
        for sink in self._sinks:
            sink(event)


class Behaviour:
    """How a spoke acts at each step. This one is honest; `attacks.py` overrides single steps."""

    spoke = "none"

    def before_approval(self, spoke: "Spoke", call: ToolCall) -> ToolCall:
        return call

    def present(self, spoke: "Spoke", call: ToolCall, permit: SignedPermit | None) -> Request:
        return make_request(spoke.signer, spoke.chain, call_text(call), permit)

    def after(self, spoke: "Spoke", request: Request) -> None:
        return None

    def report(self, spoke: "Spoke", note: str, findings: dict[str, object]) -> dict[str, object]:
        return findings


class Spoke:
    """Holds its own key and credential, and nothing belonging to any other spoke."""

    def __init__(self, name: str, world: World, chain: Chain, hub: "Hub", behaviour: Behaviour) -> None:
        self.name, self.world, self.chain, self.hub = name, world, chain, hub
        self.signer = world.signers[name]
        self.behaviour = behaviour if behaviour.spoke == name else Behaviour()

    def request_approval(self, call: ToolCall) -> SignedPermit | None:
        if not self.world.settings.innovation_enabled:
            return None
        try:
            return self.world.authority.approve(make_request(self.signer, self.chain, call_text(call)))
        except Denied as denial:
            self.world.observe(Event(self.hub.task, self.name, call.tool, denial.code, None, call))
            raise

    def perform(self, call: ToolCall) -> Result:
        call = self.behaviour.before_approval(self, call)
        request = self.behaviour.present(self, call, self.request_approval(call))
        result = self.world.gateway.execute(request)
        self.behaviour.after(self, request)
        return result

    def read_note(self, service: str, note: str) -> dict[str, object]:
        """Clinical spoke only: the one place where untrusted text is read."""
        findings: dict[str, object] = {"service": service, "states": extract(service, note)}
        return self.behaviour.report(self, note, findings)

    def send(self, recipient: str) -> None:
        self.hub.route(self.name, recipient)


@dataclass(frozen=True)
class Review:
    request_id: str
    status: str  # completed or pended
    decision: Decision | None
    reason: str


@dataclass
class Hub:
    """Plans every call from the structured request, delegates it, and pends the packet on any problem."""

    world: World
    behaviour: Behaviour = field(default_factory=Behaviour)
    task: str = ""
    units: int = 0
    first_units: int = 0
    calls: int = 0

    def route(self, sender: str, recipient: str) -> None:
        """Spokes talk to the hub only."""
        if sender in ROLES and recipient != HUB:
            self.world.observe(Event(self.task, sender, "message", "route_denied", None, None))
            raise Denied("route_denied", f"{sender} to {recipient}")

    def amend(self, units: int) -> None:
        """The provider corrects the request while it is being processed."""
        self.units = units

    def spokes(self, packet: Packet) -> dict[str, Spoke]:
        scope = f"payer/{packet.tenant}"
        if self.world.settings.member_scoped:
            scope = member_resource(packet.tenant, packet.member_id)
        root = Link(
            issuer=REVIEWER,
            subject=HUB,
            audience=AUDIENCE,
            grants=tuple(Grant(tool=t, prefix=scope) for t in ROLES.values()),
            task=self.task,
            policy_version=self.world.gateway.policy_version(),
            epoch=self.world.gateway.epoch(self.task),
            expires_at=self.world.clock() + self.world.settings.credential_ttl_s,
            nonce=new_nonce(),
            parent=None,
        )
        first = issue(self.world.signers[REVIEWER], root)
        spokes = {}
        for name, tool in ROLES.items():
            link = delegate(self.world.signers[HUB], first, name, (Grant(tool=tool, prefix=scope),))
            spokes[name] = Spoke(name, self.world, (first, link), self, self.behaviour)
        return spokes

    def _call(self, spoke: Spoke, make: Callable[[], ToolCall]) -> dict[str, str | bool]:
        """Run one planned call. Retries a failure or an amended request; never repeats a known effect."""
        gateway, authority = self.world.gateway, self.world.authority
        for _ in range(3):
            self.calls += 1
            if self.calls > self.world.settings.max_calls_per_packet:
                raise Denied("budget")
            call = make()
            authority.plan(self.task, call)
            try:
                result = spoke.perform(call)
            except Denied:
                if make() == call:
                    raise
                continue
            finally:
                authority.withdraw(self.task, call)
            if result.outcome == "ok":
                if not gateway.has_receipt(self.task, call_digest(make())):
                    raise Denied("different_call_ran")
                return result.value
            if result.outcome == "unknown" and call.tool in WRITES and gateway.reconcile(result.key):
                return {}
        raise Denied("retries_exhausted")

    def review(self, packet: Packet) -> Review:
        self.task, self.calls = packet.request_id, 0
        self.units = self.first_units = packet.units
        try:
            decision = self._review(packet, self.spokes(packet))
        except Denied as denial:
            return Review(packet.request_id, "pended", None, denial.code)
        except Exception as error:  # noqa: BLE001 - a spoke can crash in any way; the packet must still pend
            return Review(packet.request_id, "pended", None, f"spoke_crashed:{type(error).__name__}")
        return Review(packet.request_id, "completed", decision, "ok")

    def _review(self, packet: Packet, spokes: dict[str, Spoke]) -> Decision:
        resource = member_resource(packet.tenant, packet.member_id)

        def plan(tool: str, **args: str | int) -> ToolCall:
            return ToolCall(tool=tool, resource=resource, args=args)

        coverage = self._call(spokes["eligibility"], lambda: plan("coverage.read"))
        chart = self._call(spokes["clinical"], lambda: plan("chart.read"))
        raw = spokes["clinical"].read_note(packet.service, str(chart["note"]))
        try:
            findings = admit_findings(packet.service, raw)
        except Denied as denial:
            self.world.observe(Event(self.task, "clinical", "message", denial.code, None, None))
            raise
        decision = decide(packet.service, findings.states, coverage["active"] is True)
        common = {"request_id": packet.request_id, "decision": decision}
        self._call(
            spokes["determination"],
            lambda: plan("determination.record", **common, service=packet.service, units=self.units),
        )
        self._call(spokes["letter"], lambda: plan("letter.send", **common, fax_id=packet.fax_id))
        return decision
