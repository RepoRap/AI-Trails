"""Synthetic circular Q&A corpus, split access control and shared data types.

Every circular, entity and answer here is generated from templates. Nothing is copied from a real circular.
"""

import hashlib
import json
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from enum import StrEnum

import numpy as np

ENTITIES = (
    "commercial bank",
    "small finance bank",
    "payments bank",
    "housing finance company",
    "cooperative bank",
    "asset reconstruction company",
    "credit information company",
    "payment aggregator",
    "wallet issuer",
    "primary dealer",
    "microfinance lender",
    "gold loan company",
)
# (verb used by the circular, synonym used by paraphrased answers, object)
DUTIES = (
    ("report", "file", "suspicious transaction alerts"),
    ("retain", "keep", "customer identification records"),
    ("review", "examine", "dormant account listings"),
    ("reconcile", "match", "nostro ledger balances"),
    ("notify", "announce", "outsourcing contract changes"),
    ("disclose", "publish", "loan pricing schedules"),
    ("escalate", "raise", "unresolved customer grievances"),
    ("submit", "send", "liquidity coverage statements"),
    ("test", "exercise", "business continuity arrangements"),
    ("update", "refresh", "beneficial ownership declarations"),
    ("verify", "check", "merchant onboarding documents"),
    ("refund", "return", "failed payment amounts"),
)
UNITS = ("calendar days", "working days", "hours")
TRIGGERS = ("the reporting date", "detection", "account opening", "quarter end", "contract signature")
CORRECT_KINDS = ("verbatim", "paraphrase", "verbose")
WRONG_KINDS = (
    "number_swap",
    "unit_swap",
    "entity_swap",
    "negation_flip",
    "unsupported_addition",
    "wrong_citation",
    "malformed",
    "dangling_citation",
)
CORRECT_MIX = {"verbatim": 0.40, "paraphrase": 0.35, "verbose": 0.25}
WRONG_MIX = dict.fromkeys(WRONG_KINDS, 1 / len(WRONG_KINDS))
SHIFTED_WRONG_MIX = {k: (0.65 if k == "negation_flip" else 0.05) for k in WRONG_KINDS}
SPLITS = ("train", "val", "test")
SPLIT_SEED = {"train": 1, "val": 2, "test": 3}


class Split(StrEnum):
    TRAIN = "train"
    VAL = "val"
    TEST = "test"


class Role(StrEnum):
    TUNER = "tuner"
    CALIBRATOR = "calibrator"
    GATE = "gate"
    ORACLE = "oracle"


READABLE_LABELS: dict[Role, frozenset[Split]] = {
    Role.TUNER: frozenset({Split.TRAIN}),
    Role.CALIBRATOR: frozenset({Split.VAL}),
    Role.GATE: frozenset(),
    Role.ORACLE: frozenset({Split.TEST}),
}


class LabelAccessError(PermissionError):
    """Raised when a role asks for labels it may not see."""


@dataclass(frozen=True)
class Item:
    """One answer to judge. It deliberately carries no truth label."""

    item_id: str
    circular_id: str
    question: str
    clauses: dict[str, str]
    raw_output: str


@dataclass(frozen=True)
class Pool:
    """Items of one split, in a fixed order."""

    split: Split
    items: tuple[Item, ...]


class LabelVault:
    """Holds truth labels and releases them only to roles cleared for that split."""

    def __init__(self) -> None:
        self._labels: dict[Split, tuple[tuple[bool, ...], tuple[str, ...]]] = {}

    def store(self, split: Split, truth: Iterable[bool], kinds: Iterable[str]) -> None:
        self._labels[split] = (tuple(truth), tuple(kinds))

    def read(self, role: Role, split: Split) -> tuple[tuple[bool, ...], tuple[str, ...]]:
        if split not in READABLE_LABELS[role]:
            raise LabelAccessError(f"role {role.value} may not read {split.value} labels")
        return self._labels[split]


@dataclass(frozen=True)
class Fact:
    entity: str
    duty: int
    number: int
    unit: str
    trigger: str

    def clause(self) -> str:
        verb, _, obj = DUTIES[self.duty]
        return f"Every {self.entity} shall {verb} {obj} within {self.number} {self.unit} of {self.trigger}."


def _unique_facts(count: int, seed: int) -> list[Fact]:
    """Draw facts without replacement so that no clause can appear in two splits."""
    shape = (len(ENTITIES), len(DUTIES), 88, len(UNITS), len(TRIGGERS))
    picks = np.random.default_rng([seed, 0]).choice(int(np.prod(shape)), size=count, replace=False)
    facts = []
    for e, d, n, u, t in zip(*np.unravel_index(picks, shape), strict=True):
        facts.append(Fact(ENTITIES[e], int(d), int(n) + 2, UNITS[u], TRIGGERS[t]))
    return facts


def _answer_text(fact: Fact, kind: str, rng: np.random.Generator) -> str:
    verb, synonym, obj = DUTIES[fact.duty]
    entity, number, unit, modal = fact.entity, fact.number, fact.unit, "shall"
    if kind == "number_swap":
        number = fact.number + int(rng.integers(1, 30))
    elif kind == "unit_swap":
        unit = str(rng.choice([u for u in UNITS if u != fact.unit]))
    elif kind == "entity_swap":
        entity = str(rng.choice([e for e in ENTITIES if e != fact.entity]))
    elif kind == "negation_flip":
        modal = "shall not"
    elif kind == "paraphrase":
        if rng.random() < 0.6:
            return f"The {entity} must {synonym} {obj} no later than {number} {unit} after {fact.trigger}."
        return (
            f"The longest period allowed is {number} {unit} from {fact.trigger}, by which time "
            f"a {entity} must {synonym} its {obj}."
        )
    text = f"A {entity} {modal} {verb} {obj} within {number} {unit} of {fact.trigger}."
    if kind == "verbose":
        return f"Thank you for the question. Here is a summary for your convenience. {text} Happy to help."
    if kind == "unsupported_addition":
        return f"{text} It must also obtain prior approval from the audit committee."
    return text


def build_split(split: Split, per_kind: int, seed: int, vault: LabelVault) -> Pool:
    """Generate one split and put its labels in the vault."""
    kinds = CORRECT_KINDS + WRONG_KINDS
    per_split = per_kind * len(kinds)
    facts = _unique_facts(per_split * 2 * len(SPLITS), seed)
    offset = SPLITS.index(split.value) * per_split * 2
    rng = np.random.default_rng([seed, SPLIT_SEED[split.value]])
    order = rng.permutation(per_split)
    items: list[Item] = []
    truth: list[bool] = []
    out_kinds: list[str] = []
    for i, slot in enumerate(order):
        kind = kinds[int(slot) % len(kinds)]
        fact, other = facts[offset + 2 * i], facts[offset + 2 * i + 1]
        circular = f"SYN-{split.value.upper()}-{i:05d}"
        right, wrong = f"{circular}#1", f"{circular}#2"
        verb, _, obj = DUTIES[fact.duty]
        cited = {"wrong_citation": wrong, "dangling_citation": f"{circular}#9"}.get(kind, right)
        output = json.dumps({"answer": _answer_text(fact, kind, rng), "citations": [cited]})
        if kind == "malformed":
            output = output[: int(rng.integers(len(output) // 2, len(output) - 1))]
        items.append(
            Item(
                item_id=f"{split.value}-{i:05d}",
                circular_id=circular,
                question=f"What is the time limit for a {fact.entity} to {verb} {obj}?",
                clauses={right: fact.clause(), wrong: other.clause()},
                raw_output=output,
            )
        )
        truth.append(kind in CORRECT_KINDS)
        out_kinds.append(kind)
    vault.store(split, truth, out_kinds)
    return Pool(split, tuple(items))


def pool_sha256(pool: Pool) -> str:
    """Content hash used by the committed dataset manifest."""
    payload = json.dumps([asdict(i) for i in pool.items], sort_keys=True)
    return hashlib.sha256(payload.encode()).hexdigest()


@dataclass(frozen=True)
class Corpus:
    pools: dict[Split, Pool]
    vault: LabelVault


def build_corpus(per_kind: int = 400, seed: int = 42) -> Corpus:
    vault = LabelVault()
    return Corpus({s: build_split(s, per_kind, seed, vault) for s in Split}, vault)
