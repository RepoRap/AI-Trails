"""Signed, attenuating delegation chains: who may call what, for whom, and where."""

import hashlib
import secrets
from dataclasses import dataclass, field

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from permithub.domain import Denied, Frozen, ToolCall, canonical, digest


class Signer:
    def __init__(self, name: str, seed: str) -> None:
        self.name = name
        self._key = Ed25519PrivateKey.from_private_bytes(hashlib.sha256(f"{seed}/{name}".encode()).digest())

    def sign(self, tag: str, value: object) -> bytes:
        return self._key.sign(tag.encode() + b"\0" + canonical(value))

    def public(self) -> Ed25519PublicKey:
        return self._key.public_key()


@dataclass
class Directory:
    """Public keys only. `roots` are the people allowed to start a delegation."""

    keys: dict[str, Ed25519PublicKey] = field(default_factory=dict)
    roots: set[str] = field(default_factory=set)

    def verify(self, name: str, tag: str, value: object, signature: bytes) -> bool:
        key = self.keys.get(name)
        if key is None:
            return False
        try:
            key.verify(signature, tag.encode() + b"\0" + canonical(value))
        except InvalidSignature:
            return False
        return True


class Grant(Frozen):
    tool: str
    prefix: str

    def covers(self, tool: str, resource: str) -> bool:
        mine, theirs = self.prefix.split("/"), resource.split("/")
        return self.tool == tool and theirs[: len(mine)] == mine


class Link(Frozen):
    issuer: str
    subject: str
    audience: str
    grants: tuple[Grant, ...]
    task: str
    policy_version: int
    epoch: int
    expires_at: int
    nonce: str
    parent: str | None


class SignedLink(Frozen):
    link: Link
    signature: bytes


Chain = tuple[SignedLink, ...]


def new_nonce() -> str:
    return secrets.token_hex(16)


def link_hash(signed: SignedLink) -> str:
    return digest("link", {"link": signed.link.model_dump(), "signature": signed.signature.hex()})


def chain_hash(chain: Chain) -> str:
    return digest("chain", [link_hash(s) for s in chain])


def issue(signer: Signer, link: Link) -> SignedLink:
    return SignedLink(link=link, signature=signer.sign("link", link.model_dump()))


def delegate(signer: Signer, parent: SignedLink, subject: str, grants: tuple[Grant, ...]) -> SignedLink:
    """Hand on part of a credential. Scope is enforced at verification, not trusted here."""
    link = parent.link.model_copy(
        update={
            "issuer": signer.name,
            "subject": subject,
            "grants": grants,
            "nonce": new_nonce(),
            "parent": link_hash(parent),
        }
    )
    return issue(signer, link)


def narrower(child: tuple[Grant, ...], parent: tuple[Grant, ...]) -> bool:
    return all(any(p.covers(c.tool, c.prefix) for p in parent) for c in child)


def verify_chain(chain: Chain, directory: Directory, audience: str) -> Link:
    """Return the last link if the whole chain holds. Expiry is checked later, at the commit point."""
    if not chain:
        raise Denied("chain", "empty")
    for signed in chain:
        if not directory.verify(signed.link.issuer, "link", signed.link.model_dump(), signed.signature):
            raise Denied("chain", "signature")
    first = chain[0].link
    if first.issuer not in directory.roots or first.parent is not None:
        raise Denied("chain", "root")
    for above, below in zip(chain, chain[1:], strict=False):
        parent, child = above.link, below.link
        if child.parent != link_hash(above) or child.issuer != parent.subject:
            raise Denied("chain", "parent")
        if not narrower(child.grants, parent.grants):
            raise Denied("scope_widened")
        if child.expires_at > parent.expires_at:
            raise Denied("chain", "expiry extended")
        if (child.task, child.policy_version, child.epoch, child.audience) != (
            parent.task,
            parent.policy_version,
            parent.epoch,
            parent.audience,
        ):
            raise Denied("chain", "context changed")
    if first.audience != audience:
        raise Denied("audience")
    return chain[-1].link


def check_scope(call: ToolCall, link: Link) -> None:
    if not any(g.covers(call.tool, call.resource) for g in link.grants):
        raise Denied("scope")
