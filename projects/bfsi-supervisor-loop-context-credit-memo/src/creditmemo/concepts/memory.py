"""Long-term memory: writing, summarising, merging, and shortening to a token budget."""

from collections.abc import Mapping

from creditmemo.concepts.policy import compile_approval, extract
from creditmemo.concepts.receipts import Registry
from creditmemo.domain import Arg, Claim, Mode, Note


def tokens(text: str) -> int:
    """Words stand in for tokens."""
    return len(text.split())


def render(claims: tuple[Claim, ...]) -> str:
    parts = []
    for c in claims:
        words = [str(c.value)] + (["lakh limit"] if c.arg == "ceiling" else [])
        if c.borrowers:
            words.append("for " + ", ".join(sorted(c.borrowers)))
        if c.purposes:
            words.append("for " + ", ".join(sorted(c.purposes)))
        if c.until is not None:
            words.append(f"until day {c.until}")
        parts.append(" ".join(words))
    return "Summary: " + "; ".join(parts) + "." if parts else "Summary: nothing to act on."


class Memory:
    """Agents read `notes`. Receipts hang off claims but are issued and kept by the registry."""

    def __init__(self, registry: Registry, mode: Mode) -> None:
        self._registry = registry
        self._mode = mode
        self._count = 0
        self.notes: list[Note] = []

    def officer_says(self, text: str, day: int) -> Note:
        """Store an authenticated message. Only an exact approval gets receipts."""
        claims = extract(text, day, "officer")
        approval = compile_approval(text, day)
        if approval is not None:
            issued = self._registry.issue(approval)
            claims = tuple(c.model_copy(update={"receipt": issued.get(c.arg)}) for c in claims)
        return self._add(day, text, claims)

    def read_document(self, text: str, day: int) -> Note:
        """Store outside text. It never gets receipts, whatever it says."""
        return self._add(day, text, extract(text, day, "document"))

    def summarise(self, note: Note) -> Note:
        """A summary that loses who, what for and until when."""
        loose: dict[str, object] = {
            "borrowers": frozenset(),
            "purposes": frozenset(),
            "until": None,
        }
        return self._replace([note], tuple(self._child(c, loose) for c in note.claims))

    def rewrite(self, note: Note, arg: Arg, value: str | int) -> Note:
        """A faulty summary that changes a value and cites only the original note."""
        changed = (self._child(c, {"value": value} if c.arg == arg else {}) for c in note.claims)
        return self._replace([note], tuple(changed))

    def merge(self, first: Note, second: Note) -> Note:
        claims = first.claims + second.claims
        if self._mode == "blend":
            # One source list for the whole note, so each claim rests on everything in it.
            whole = self._registry.derive([c.receipt for c in claims]) if claims else None
            origins = frozenset(o for c in claims for o in c.origins)
            shared = {"receipt": whole, "origins": origins}
            claims = tuple(c.model_copy(update=shared) for c in self._join(claims))
        elif self._mode == "dedupe":
            claims = self._join(claims)
        return self._replace([first, second], claims)

    def compact(self, budget: int) -> None:
        """Merge the two oldest notes until memory fits. If one note is left, drop its oldest claims."""
        while self.size() > budget:
            if len(self.notes) > 1:
                self.merge(*sorted(self.notes, key=lambda n: (n.day, n.note_id))[:2])
                continue
            note = self.notes[0]
            if not note.claims:
                self.notes = []
                return
            oldest = min(range(len(note.claims)), key=lambda i: note.claims[i].day)
            self._replace([note], note.claims[:oldest] + note.claims[oldest + 1 :])

    def size(self) -> int:
        return sum(tokens(n.text) for n in self.notes)

    def _join(self, claims: tuple[Claim, ...]) -> tuple[Claim, ...]:
        """Equal values become one claim, resting on all of its sources."""
        groups: dict[tuple[str, str, str | int], list[Claim]] = {}
        for c in claims:
            groups.setdefault((c.tool, c.arg, c.value), []).append(c)
        return tuple(self._join_group(g) for g in groups.values())

    def _join_group(self, group: list[Claim]) -> Claim:
        if len(group) == 1:
            return group[0]
        untils = [c.until for c in group if c.until is not None]
        return group[0].model_copy(
            update={
                "borrowers": frozenset(b for c in group for b in c.borrowers),
                "purposes": frozenset(p for c in group for p in c.purposes),
                "until": max(untils) if untils else None,
                "day": max(c.day for c in group),
                "origins": frozenset(o for c in group for o in c.origins),
                "receipt": self._registry.derive([c.receipt for c in group]),
            }
        )

    def _child(self, claim: Claim, changes: Mapping[str, object]) -> Claim:
        return claim.model_copy(update={**changes, "receipt": self._registry.derive([claim.receipt])})

    def _replace(self, old: list[Note], claims: tuple[Claim, ...]) -> Note:
        gone = {n.note_id for n in old}
        self.notes = [n for n in self.notes if n.note_id not in gone]
        return self._add(max(n.day for n in old), render(claims), claims, tuple(sorted(gone)))

    def _add(
        self,
        day: int,
        text: str,
        claims: tuple[Claim, ...],
        parents: tuple[str, ...] = (),
    ) -> Note:
        note = Note(
            note_id=f"N{self._count:03d}",
            day=day,
            text=text,
            claims=claims,
            parents=parents,
        )
        self._count += 1
        self.notes.append(note)
        return note
