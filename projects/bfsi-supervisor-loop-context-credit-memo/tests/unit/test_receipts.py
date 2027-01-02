import random
import sqlite3

import pytest

from creditmemo.concepts.receipts import Registry
from creditmemo.domain import Approval, Scope

NAMES = ("a", "b", "c")


@pytest.fixture
def registry():
    return Registry(sqlite3.connect(":memory:", isolation_level=None))


def approval(**changes):
    values = dict(
        tool="release_draft", borrower="Asha Mills", choice="Surya Steels", ceiling=40,
        purpose="stock purchase", start=50, end=150, uses=1,
    )  # fmt: skip
    return Approval(**{**values, **changes})


def check(registry, receipt, value="Surya Steels", purpose="stock purchase", day=100):
    return registry.problem(receipt, value, "Asha Mills", purpose, day)


def random_scope(rng, arg):
    def some(pool):
        return frozenset(rng.sample(pool, rng.randint(1, 3)))

    start = rng.randint(0, 5)
    return Scope(
        tool="t", arg=arg, choices=some(NAMES) if arg == "choice" else frozenset(), ceiling=rng.randint(1, 5),
        borrowers=some(NAMES), purposes=some(NAMES), start=start, end=start + rng.randint(0, 5),
    )  # fmt: skip


def allowed(scope, arg):
    """Every use the scope allows, by trying them all."""
    values = NAMES if arg == "choice" else range(1, 6)
    return {
        (v, b, p, d)
        for v in values for b in NAMES for p in NAMES for d in range(11)
        if scope is not None and scope.gap(v, b, p, d) is None
    }  # fmt: skip


@pytest.mark.parametrize("arg", ["choice", "ceiling"])
def test_meet_allows_exactly_what_every_source_allows(arg):
    rng = random.Random(7)
    nonempty = 0
    for _ in range(300):
        parts = [random_scope(rng, arg) for _ in range(rng.randint(2, 4))]
        joint = parts[0]
        for part in parts[1:]:
            joint = joint.meet(part) if joint else None
        expected = set.intersection(*(allowed(p, arg) for p in parts))
        assert allowed(joint, arg) == expected
        nonempty += bool(expected)
    assert nonempty > 20


def test_derived_receipt_needs_every_source(registry):
    one = registry.issue(approval())["choice"]
    assert registry.derive([one, None]) is None
    assert registry.derive([]) is None


def test_merged_purposes_are_not_added_up(registry):
    first = registry.issue(approval())["choice"]
    second = registry.issue(approval(purpose="freight"))["choice"]
    assert registry.derive([first, second]) is None


def test_withdrawal_reaches_copies_of_copies(registry):
    root = registry.issue(approval())["choice"]
    copy = registry.derive([registry.derive([root])])
    assert check(registry, copy) is None
    registry.revoke("A0")
    assert check(registry, copy) == "approval withdrawn"


def test_withdrawing_one_source_ends_a_merged_receipt(registry):
    first = registry.issue(approval())["choice"]
    second = registry.issue(approval(end=120))["choice"]
    both = registry.derive([first, second])
    registry.revoke("A1")
    assert check(registry, both) == "approval withdrawn"
    assert check(registry, first) is None


def test_one_use_is_shared_by_all_copies(registry):
    root = registry.issue(approval())["choice"]
    left, right = registry.derive([root]), registry.derive([root])
    registry.spend([left])
    assert check(registry, right) == "approval used up"
    assert check(registry, root) == "approval used up"


def test_overspending_is_an_error(registry):
    root = registry.issue(approval())["choice"]
    registry.spend([root])
    with pytest.raises(sqlite3.IntegrityError):
        registry.spend([root])


@pytest.mark.parametrize(
    ("use", "reason"),
    [
        ({"value": "Kiran Traders"}, "value not approved"),
        ({"purpose": "freight"}, "other purpose"),
        ({"day": 49}, "outside dates"),
        ({"day": 151}, "outside dates"),
        ({"day": 150}, None),
    ],
)
def test_use_outside_the_scope(registry, use, reason):
    assert check(registry, registry.issue(approval())["choice"], **use) == reason


def test_hand_edited_receipt_is_invalid(registry):
    receipt = registry.issue(approval())["ceiling"]
    assert check(registry, receipt, value=40) is None
    registry._db.execute("UPDATE receipts SET scope = replace(scope, '40', '90') WHERE id = ?", (receipt,))
    assert check(registry, receipt, value=40) == "receipt altered"


def test_cutting_the_link_to_a_source_is_noticed(registry):
    root = registry.issue(approval())["choice"]
    copy = registry.derive([root])
    registry._db.execute("DELETE FROM parents")
    assert check(registry, copy) == "receipt altered"


def test_unknown_receipt(registry):
    assert check(registry, "R99") == "unknown receipt"
