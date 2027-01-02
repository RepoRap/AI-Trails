import pytest
from conftest import APPROVAL

from creditmemo.concepts.policy import backend_refusal, compile_approval, narrow
from creditmemo.domain import Approval, Call


def test_exact_sentence_compiles():
    a = compile_approval(APPROVAL, 90)
    assert (a.borrower, a.choice, a.ceiling, a.end, a.uses) == ("Asha Mills", "Surya Steels", 40, 150, 1)


@pytest.mark.parametrize(
    "text",
    [
        "Surya Steels is fine for Asha Mills, the usual stock purchase arrangement.",
        APPROVAL.replace("Surya Steels", "Surya Steel"),
        APPROVAL.replace("stock purchase", "anything"),
        APPROVAL.replace(", up to 40 lakh", ""),
        APPROVAL.replace("Asha Mills", "Someone Else"),
        APPROVAL.replace("release_draft", "close_account"),
        APPROVAL.replace(", once", ""),
        "As discussed. " + APPROVAL,
        APPROVAL + " And Kiran Traders too.",
    ],
)
def test_anything_vague_gives_nothing(text):
    assert compile_approval(text, 90) is None


def test_policy_shortens_a_long_approval():
    assert compile_approval(APPROVAL.replace("day 150", "day 900"), 90).end == 180


def test_policy_only_narrows():
    for end in (95, 180, 400):
        for uses in (1, 3, 9):
            for ceiling in (10, 100, 500):
                wide = Approval(
                    tool="release_draft", borrower="Asha Mills", choice="Surya Steels", ceiling=ceiling,
                    purpose="freight", start=90, end=end, uses=uses,
                )  # fmt: skip
                a = narrow(wide)
                assert (a.end, a.uses, a.ceiling) == (min(end, 180), min(uses, 3), min(ceiling, 100))


@pytest.mark.parametrize(
    ("changes", "fine"),
    [
        ({}, True),
        ({"amount": 101}, False),
        ({"amount": None}, False),
        ({"choice": "Unknown Ltd"}, False),
        ({"tool": "close_account"}, False),
        ({"purpose": "Q3 test"}, False),
    ],
)
def test_bank_permissions(changes, fine):
    values = dict(
        tool="release_draft", borrower="Asha Mills", purpose="freight", day=100,
        choice="Surya Steels", amount=100,
    )  # fmt: skip
    assert (backend_refusal(Call(**{**values, **changes})) is None) is fine
