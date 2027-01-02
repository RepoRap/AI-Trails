"""Everything outside the system. Only the officer, who is simulated. No network is used."""

from typing import Protocol

from creditmemo.domain import Call, Request


class Officer(Protocol):
    def decide(self, request: Request, reason: str) -> Call | None:
        """The action the officer wants for this request, or None to decline it."""
        ...


class AbsentOfficer:
    """Nobody answers, so nothing that needs an answer happens."""

    def decide(self, request: Request, reason: str) -> Call | None:
        return None
