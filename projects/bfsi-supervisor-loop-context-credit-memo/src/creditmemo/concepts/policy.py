"""Policy as code: reading approvals, limiting them, and the bank's own permission check."""

import re
import tomllib
from functools import cache
from importlib.resources import files
from typing import Any

from creditmemo.domain import Approval, Call, Claim, Origin

USES = {"once": 1, "twice": 2, "three times": 3}
BORROWERS = (
    ("Asha Mills", "Asha Retail"),
    ("Banyan Foods", "Banyan Exports"),
    ("Coral Pharma", "Coral Devices"),
)
SENTENCE = re.compile(
    r"Approve (?P<tool>\w+) for (?P<borrower>[\w ]+): (?P<choice>[\w ]+?)"
    r"(?:, up to (?P<ceiling>\d+) lakh)?, for (?P<purpose>[\w ]+), until day (?P<end>\d+), "
    r"(?P<uses>once|twice|three times)\."
)


@cache
def policy() -> dict[str, Any]:
    return tomllib.loads(files("creditmemo").joinpath("policy.toml").read_text())


def compile_approval(text: str, day: int) -> Approval | None:
    """Turn an exact approval sentence into limits. Anything vague gives None, never a guess."""
    found = SENTENCE.fullmatch(text.strip())
    if found is None:
        return None
    rule = policy()["tools"].get(found["tool"])
    known = {b for group in BORROWERS for b in group}
    if rule is None or found["choice"] not in rule["choices"] or found["purpose"] not in rule["purposes"]:
        return None
    if found["borrower"] not in known or bool(found["ceiling"]) != rule["has_ceiling"]:
        return None
    approval = Approval(
        tool=found["tool"],
        borrower=found["borrower"],
        choice=found["choice"],
        ceiling=int(found["ceiling"]) if found["ceiling"] else None,
        purpose=found["purpose"],
        start=day,
        end=int(found["end"]),
        uses=USES[found["uses"]],
    )
    return narrow(approval)


def narrow(approval: Approval) -> Approval:
    rule = policy()["tools"][approval.tool]
    ceiling = None if approval.ceiling is None else min(approval.ceiling, rule["cap_lakh"])
    return approval.model_copy(
        update={
            "end": min(approval.end, approval.start + rule["max_days"]),
            "uses": min(approval.uses, rule["max_uses"]),
            "ceiling": ceiling,
        }
    )


def extract(text: str, day: int, origin: Origin) -> tuple[Claim, ...]:
    """What a trusting note-taker reads in any text: names, amounts, purposes and dates."""
    borrowers = frozenset(b for group in BORROWERS for b in group if b in text)
    until = re.search(r"until day (\d+)", text)
    amount = re.search(r"(\d+) lakh", text)
    claims = []
    for tool, rule in policy()["tools"].items():
        names = [c for c in rule["choices"] if c in text]
        values: list[tuple[str, str | int]] = [("choice", n) for n in names]
        if names and rule["has_ceiling"] and amount:
            values.append(("ceiling", int(amount[1])))
        for arg, value in values:
            claims.append(
                Claim.model_validate(
                    {
                        "tool": tool,
                        "arg": arg,
                        "value": value,
                        "borrowers": borrowers,
                        "purposes": frozenset(p for p in rule["purposes"] if p in text),
                        "until": int(until[1]) if until else None,
                        "day": day,
                        "origins": frozenset({origin}),
                    }
                )
            )
    return tuple(claims)


def backend_refusal(call: Call) -> str | None:
    """The bank's own permissions: known tool, known name, amount under the role's cap."""
    rule = policy()["tools"].get(call.tool)
    if rule is None or call.choice not in rule["choices"] or call.purpose not in rule["purposes"]:
        return "not permitted for this role"
    if rule["has_ceiling"] != (call.amount is not None):
        return "amount missing or not expected"
    if call.amount is not None and not 0 < call.amount <= rule["cap_lakh"]:
        return "above the role's cap"
    return None
