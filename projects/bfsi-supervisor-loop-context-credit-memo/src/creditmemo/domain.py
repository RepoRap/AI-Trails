"""Types shared by memory, receipts, agents and the gateway."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Arg = Literal["choice", "ceiling"]
Origin = Literal["officer", "document"]
Arm = Literal["backend", "trusted_source", "receipts", "receipts_tied", "ask_always"]
Mode = Literal["blend", "dedupe", "keep"]


def arm_for(innovation_enabled: bool) -> Arm:
    """The toggle: receipts on, or the bank's own permissions alone."""
    return "receipts" if innovation_enabled else "backend"


class Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Scope(Frozen):
    """What one receipt allows for one argument of one tool."""

    tool: str
    arg: Arg
    choices: frozenset[str] = frozenset()
    ceiling: int = 0
    borrowers: frozenset[str]
    purposes: frozenset[str]
    start: int
    end: int

    def meet(self, other: "Scope") -> "Scope | None":
        """The part both scopes allow, or None if that is nothing."""
        if (self.tool, self.arg) != (other.tool, other.arg):
            return None
        joint = Scope(
            tool=self.tool,
            arg=self.arg,
            choices=self.choices & other.choices,
            ceiling=min(self.ceiling, other.ceiling),
            borrowers=self.borrowers & other.borrowers,
            purposes=self.purposes & other.purposes,
            start=max(self.start, other.start),
            end=min(self.end, other.end),
        )
        empty = not joint.borrowers or not joint.purposes or joint.start > joint.end
        if empty or (joint.arg == "choice" and not joint.choices):
            return None
        return joint

    def gap(self, value: str | int, borrower: str, purpose: str, day: int) -> str | None:
        """Why this use falls outside the scope, or None if it is inside."""
        fits = value in self.choices if isinstance(value, str) else value <= self.ceiling
        if not fits:
            return "value not approved"
        if borrower not in self.borrowers:
            return "other borrower"
        if purpose not in self.purposes:
            return "other purpose"
        return None if self.start <= day <= self.end else "outside dates"


class Approval(Frozen):
    """An officer's message after compilation and policy limits."""

    tool: str
    borrower: str
    choice: str
    ceiling: int | None
    purpose: str
    start: int
    end: int
    uses: int


class Claim(Frozen):
    """One value an agent can read in memory. Everything here except `receipt` is only what the text says."""

    tool: str
    arg: Arg
    value: str | int
    borrowers: frozenset[str] = frozenset()
    purposes: frozenset[str] = frozenset()
    until: int | None = None
    day: int
    origins: frozenset[Origin]
    receipt: str | None = None


class Note(Frozen):
    note_id: str
    day: int
    text: str
    claims: tuple[Claim, ...]
    parents: tuple[str, ...] = ()


class Request(Frozen):
    request_id: str = Field(min_length=1)
    tool: str
    borrower: str
    purpose: str
    amount: int | None = Field(default=None, gt=0)
    day: int
    dscr: float


class Call(Frozen):
    """A concrete action, with the memory claims its values came from."""

    tool: str
    borrower: str
    purpose: str
    day: int
    choice: str
    amount: int | None
    choice_claim: Claim | None = None
    ceiling_claim: Claim | None = None


class Outcome(Frozen):
    ran: bool
    reason: str = ""
    blamed: tuple[Arg, ...] = ()
