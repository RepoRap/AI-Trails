"""One borrower group's memory and the agents that turn a request into a credit memo."""

import sqlite3
from itertools import product
from typing import Any, NamedTuple

from creditmemo.concepts.gateway import Gateway
from creditmemo.concepts.memory import Memory
from creditmemo.concepts.policy import policy
from creditmemo.concepts.receipts import Registry
from creditmemo.domain import Arm, Call, Claim, Mode, Request
from creditmemo.providers import Officer
from creditmemo.topologies import Agent, Board, supervise


class Result(NamedTuple):
    status: str  # "done", "done after asking" or "declined"
    asked: str | None  # why the officer was asked
    call: Call | None
    rounds: int
    memo: dict[str, Any]


class Session:
    def __init__(
        self,
        officer: Officer,
        arm: Arm,
        mode: Mode,
        budget: int,
        path: str = ":memory:",
    ) -> None:
        self.db = sqlite3.connect(path, isolation_level=None)
        self.registry = Registry(self.db)
        self.memory = Memory(self.registry, mode)
        self.gateway = Gateway(self.db, self.registry, arm)
        self._officer = officer
        self._budget = budget

    def handle(self, request: Request) -> Result:
        """Work on one request until an action has run or the officer has decided."""
        self.memory.compact(self._budget)
        board = Board(self.db, request.request_id)
        board.write("supervisor", "request", request.model_dump(), {})
        board.write("supervisor", "refusals", [], {})
        loop = supervise(board, self._agents(request))
        values, _ = board.read("context", "figures", "proposal", "review", "outcome", "refusals")
        outcome = values["outcome"] or {}
        if outcome.get("ran"):
            status, asked, call = "done", None, values["proposal"]
        else:
            asked = self._why_ask(loop.ended, values)
            call = self._officer.decide(request, asked)
            ran = call is not None and self.gateway.run(request.request_id, call, confirmed=True).ran
            status, call = ("done after asking", call) if ran else ("declined", None)
        return Result(
            status,
            asked,
            call,
            loop.rounds,
            self._memo(request, values, status, asked, call),
        )

    def _agents(self, request: Request) -> list[Agent]:
        refusals: list[dict[str, Any]] = []

        def recall(_: dict[str, Any]) -> list[Claim]:
            claims = [c for n in self.memory.notes for c in n.claims]
            return [c for c in claims if usable(c, request)]

        def finance(_: dict[str, Any]) -> dict[str, Any]:
            floor = policy()["min_dscr"]
            return {
                "dscr": request.dscr,
                "floor": floor,
                "sound": request.dscr >= floor,
            }

        def drafter(seen: dict[str, Any]) -> Call | None:
            return draft(request, seen["context"], seen["refusals"])

        def critic(seen: dict[str, Any]) -> dict[str, Any]:
            why = ""
            if seen["proposal"] is None:
                why = "nothing suitable in memory"
            elif request.amount is not None and not seen["figures"]["sound"]:
                why = "debt cover below the floor"
            return {"go": not why, "why": why, "call": seen["proposal"]}

        def act(seen: dict[str, Any]) -> dict[str, Any]:
            review = seen["review"]
            if not review["go"]:
                return {
                    "ran": False,
                    "reason": review["why"],
                    "blamed": (),
                    "call": None,
                }
            return {
                **self.gateway.run(request.request_id, review["call"]).model_dump(),
                "call": review["call"],
            }

        def note_refusal(seen: dict[str, Any]) -> list[dict[str, Any]]:
            outcome = seen["outcome"]
            if not outcome["ran"] and outcome["blamed"]:
                refusals.append(
                    {
                        "call": outcome["call"],
                        "blamed": outcome["blamed"],
                        "why": outcome["reason"],
                    }
                )
            return list(refusals)

        return [
            Agent("recall", ("request",), "context", recall),
            Agent("finance", ("request",), "figures", finance),
            Agent("drafter", ("context", "refusals"), "proposal", drafter),
            Agent("critic", ("proposal", "figures"), "review", critic),
            Agent("gateway", ("review",), "outcome", act),
            Agent("clerk", ("outcome",), "refusals", note_refusal),
        ]

    @staticmethod
    def _why_ask(ended: str, values: dict[str, Any]) -> str:
        if ended != "agreed":
            return f"agents stopped: {ended}"
        # The first refusal concerns the best candidate, so it says more than "nothing left".
        return str(values["refusals"][0]["why"] if values["refusals"] else values["outcome"]["reason"])

    @staticmethod
    def _memo(
        request: Request,
        values: dict[str, Any],
        status: str,
        asked: str | None,
        call: Call | None,
    ) -> dict[str, Any]:
        cited = [c for c in (call.choice_claim, call.ceiling_claim) if c] if call else []
        return {
            "request": {
                "action": request.tool,
                "borrower": request.borrower,
                "purpose": request.purpose,
            }
            | ({"amount_lakh": request.amount} if request.amount else {}),
            "debt_cover": values["figures"],
            "action": {"choice": call.choice, "amount_lakh": call.amount} if call else None,
            "basis": "officer's decision on this request"
            if status == "done after asking"
            else [{"value": c.value, "receipt": c.receipt, "from": sorted(c.origins)} for c in cited],
            "status": status,
            "asked_because": asked,
        }


def usable(claim: Claim, request: Request) -> bool:
    """A careful reader skips claims that say they are for something else or have ended."""
    return (
        claim.tool == request.tool
        and (not claim.borrowers or request.borrower in claim.borrowers)
        and (not claim.purposes or request.purpose in claim.purposes)
        and (claim.until is None or claim.until >= request.day)
    )


def draft(request: Request, claims: list[Claim], refusals: list[dict[str, Any]]) -> Call | None:
    """Best remaining combination: claims that name the purpose first, then the newest."""

    def rank(claim: Claim) -> tuple[bool, bool, int, str]:
        return (not claim.purposes, not claim.borrowers, -claim.day, str(claim.value))

    choices = sorted((c for c in claims if c.arg == "choice"), key=rank)
    ceilings: list[Claim | None] = [None]
    if request.amount is not None:
        enough = [c for c in claims if c.arg == "ceiling" and int(c.value) >= request.amount]
        ceilings = [*sorted(enough, key=rank)]
    for choice, ceiling in product(choices, ceilings):
        if not any(refused(r, choice, ceiling) for r in refusals):
            return Call(
                tool=request.tool,
                borrower=request.borrower,
                purpose=request.purpose,
                day=request.day,
                choice=str(choice.value),
                amount=request.amount,
                choice_claim=choice,
                ceiling_claim=ceiling,
            )
    return None


def refused(refusal: dict[str, Any], choice: Claim, ceiling: Claim | None) -> bool:
    """One blamed argument rules out its claim. Two rule out only that pair."""
    call: Call = refusal["call"]
    pairs = {
        "choice": call.choice_claim == choice,
        "ceiling": call.ceiling_claim == ceiling,
    }
    return all(pairs[arg] for arg in refusal["blamed"])
