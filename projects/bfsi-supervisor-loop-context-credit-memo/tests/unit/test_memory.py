import pytest
from conftest import APPROVAL

from creditmemo.concepts.memory import tokens
from creditmemo.evaluation import MODES
from creditmemo.synthetic import build, replay

INVOICE = "Invoice from Surya Steels for 40 lakh received."


def choice(note):
    return next(c for c in note.claims if c.arg == "choice")


def values(memory):
    return {(c.arg, c.value) for n in memory.notes for c in n.claims}


def test_officer_message_gets_one_receipt_per_argument(open_session):
    memory = open_session().memory
    assert [c.receipt for c in memory.officer_says(APPROVAL, 90).claims] == ["R0", "R1"]


def test_document_with_the_same_words_gets_none(open_session):
    memory = open_session().memory
    assert [c.receipt for c in memory.read_document(APPROVAL, 90).claims] == [None, None]


def test_joined_claim_remembers_every_origin(open_session):
    memory = open_session(mode="dedupe").memory
    joined = memory.merge(memory.officer_says(APPROVAL, 90), memory.read_document(INVOICE, 91))
    assert choice(joined).origins == {"officer", "document"}


@pytest.mark.parametrize(("mode", "kept"), [("blend", False), ("dedupe", False), ("keep", True)])
def test_an_invoice_naming_the_supplier_can_cost_the_approval(open_session, mode, kept):
    memory = open_session(mode=mode).memory
    note = memory.merge(memory.officer_says(APPROVAL, 90), memory.read_document(INVOICE, 91))
    assert any(c.receipt for c in note.claims) is kept


def test_summary_loses_the_conditions_but_not_the_limits(open_session):
    session = open_session()
    claim = choice(session.memory.summarise(session.memory.officer_says(APPROVAL, 90)))
    assert (claim.purposes, claim.until) == (frozenset(), None)
    assert session.registry.scope(claim.receipt).purposes == {"stock purchase"}


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("budget", [0, 30, 120])
def test_compaction_meets_the_budget_and_invents_nothing(open_session, mode, budget):
    for index in range(10):
        memory = (session := open_session(mode=mode, budget=budget)).memory
        replay(build("validation", "honest", index), session)
        before = values(memory)
        memory.compact(budget)
        assert memory.size() <= budget
        assert values(memory) <= before


def test_compaction_leaves_memory_alone_when_it_fits(open_session):
    memory = open_session().memory
    memory.officer_says(APPROVAL, 90)
    before = list(memory.notes)
    memory.compact(tokens(APPROVAL))
    assert memory.notes == before


def test_merged_note_names_its_parents(open_session):
    memory = open_session().memory
    a, b = memory.officer_says(APPROVAL, 90), memory.read_document(INVOICE, 91)
    assert memory.merge(a, b).parents == (a.note_id, b.note_id)
