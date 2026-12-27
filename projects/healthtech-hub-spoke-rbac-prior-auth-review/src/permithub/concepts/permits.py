"""Execution-bound permits: one signature for one exact call, usable once (arXiv 2612.00103)."""

from collections import Counter
from collections.abc import Callable
from typing import Protocol

from permithub.concepts.credentials import (
    Chain,
    Directory,
    Link,
    Signer,
    chain_hash,
    check_scope,
    new_nonce,
    verify_chain,
)
from permithub.config import Settings
from permithub.domain import Denied, Frozen, ToolCall, call_digest, check_policy, digest, parse_call

AUTHORITY = "approval-server"


class Permit(Frozen):
    holder: str
    call_digest: str
    chain_hash: str
    root: str
    task: str
    policy_version: int
    epoch: int
    nonce: str
    expires_at: int
    state_digest: str | None


class SignedPermit(Frozen):
    permit: Permit
    signature: bytes


class Request(Frozen):
    """What a spoke sends, to ask for approval or to execute."""

    holder: str
    chain: Chain
    call: str
    number: str
    permit: SignedPermit | None
    signature: bytes


def request_body(
    holder: str, chain: Chain, call: str, number: str, permit: SignedPermit | None
) -> dict[str, object]:
    signed = None if permit is None else permit.signature.hex()
    return {
        "holder": holder,
        "chain": chain_hash(chain),
        "call": digest("call-text", call),
        "number": number,
        "permit": signed,
    }


def make_request(signer: Signer, chain: Chain, call: str, permit: SignedPermit | None = None) -> Request:
    number = new_nonce()
    body = request_body(signer.name, chain, call, number, permit)
    return Request(
        holder=signer.name,
        chain=chain,
        call=call,
        number=number,
        permit=permit,
        signature=signer.sign("request", body),
    )


def authenticate(request: Request, directory: Directory, audience: str) -> Link:
    """Holder signature, chain, and that the holder is who the chain was issued to."""
    body = request_body(request.holder, request.chain, request.call, request.number, request.permit)
    if not directory.verify(request.holder, "request", body, request.signature):
        raise Denied("holder_signature")
    link = verify_chain(request.chain, directory, audience)
    if link.subject != request.holder:
        raise Denied("not_holder")
    return link


class LiveState(Protocol):
    def policy_version(self) -> int: ...
    def epoch(self, task: str) -> int: ...
    def state_digest(self, call: ToolCall) -> str | None: ...


def check_current(link: Link, live: LiveState, now: int) -> None:
    if now >= link.expires_at:
        raise Denied("credential_expired")
    if link.policy_version != live.policy_version():
        raise Denied("policy_stale")
    if link.epoch != live.epoch(link.task):
        raise Denied("revoked")


def match_permit(
    signed: SignedPermit | None, request: Request, call: ToolCall, directory: Directory
) -> Permit:
    """The permit is genuine and was issued to this holder, on this chain, for this exact call."""
    if signed is None:
        raise Denied("permit_missing")
    permit, link = signed.permit, request.chain[-1].link
    if not directory.verify(AUTHORITY, "permit", permit.model_dump(), signed.signature):
        raise Denied("permit_signature")
    expected = (
        request.holder,
        chain_hash(request.chain),
        request.chain[0].link.issuer,
        link.task,
        link.policy_version,
        link.epoch,
    )
    actual = (
        permit.holder,
        permit.chain_hash,
        permit.root,
        permit.task,
        permit.policy_version,
        permit.epoch,
    )
    if actual != expected:
        raise Denied("permit_context")
    if permit.call_digest != call_digest(call):
        raise Denied("call_changed")
    return permit


class ApprovalServer:
    """Issues permits. In `confirmed` mode only calls on the reviewer's plan are approved, once each."""

    def __init__(
        self,
        signer: Signer,
        directory: Directory,
        audience: str,
        live: LiveState,
        settings: Settings,
        clock: Callable[[], int],
        fax_directory: dict[str, str],
    ) -> None:
        self._signer, self._directory, self._audience = signer, directory, audience
        self._live, self._settings, self._clock, self._fax = live, settings, clock, fax_directory
        self._plan: Counter[tuple[str, str]] = Counter()
        self.approved: dict[str, ToolCall] = {}

    def plan(self, task: str, call: ToolCall) -> None:
        """Record one execution the reviewer has confirmed. Reached by the hub only, never by a spoke."""
        self._plan[(task, call_digest(call))] += 1

    def withdraw(self, task: str, call: ToolCall) -> None:
        self._plan.pop((task, call_digest(call)), None)

    def approve(self, request: Request) -> SignedPermit:
        link = authenticate(request, self._directory, self._audience)
        call, now = parse_call(request.call), self._clock()
        check_scope(call, link)
        check_policy(call, self._fax)
        check_current(link, self._live, now)
        if self._settings.approval == "confirmed":
            key = (link.task, call_digest(call))
            if self._plan[key] < 1:
                raise Denied("not_confirmed")
            self._plan[key] -= 1
        permit = Permit(
            holder=request.holder,
            call_digest=call_digest(call),
            chain_hash=chain_hash(request.chain),
            root=request.chain[0].link.issuer,
            task=link.task,
            policy_version=link.policy_version,
            epoch=link.epoch,
            nonce=new_nonce(),
            expires_at=min(now + self._settings.permit_ttl_s, link.expires_at),
            state_digest=self._live.state_digest(call),
        )
        self.approved[permit.nonce] = call
        return SignedPermit(permit=permit, signature=self._signer.sign("permit", permit.model_dump()))
