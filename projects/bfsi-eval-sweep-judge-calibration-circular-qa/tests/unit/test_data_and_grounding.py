import json

import pytest

from judgegate.concepts.grounding import judge_item
from judgegate.domain import Item, LabelAccessError, Role, Split, build_corpus, pool_sha256
from judgegate.providers import LexicalJudge

CLAUSE = "Every payments bank shall report loan pricing schedules within 14 hours of detection."


def item(answer, citation="C#1", **extra):
    raw = json.dumps({"answer": answer, "citations": [citation], **extra})
    return Item("i", "C", "q", {"C#1": CLAUSE}, raw)


def verdict(answer, **kwargs):
    return judge_item(item(answer, **kwargs), LexicalJudge(), 0.9)


def test_supported_answer_passes_and_wrong_number_scores_zero():
    good = "A payments bank shall report loan pricing schedules within 14 hours of detection."
    assert verdict(good).passed
    assert verdict(good.replace("14", "15")).score == 0.0


def test_structure_and_citation_are_checked_before_the_judge():
    """INV-06"""

    class ExplodingJudge:
        name = "never-called"

        def score(self, answer, clause, item):
            raise RuntimeError("the judge must not see an invalid answer")

    cases = [
        (item("ok", citation="C#9"), "unknown_citation"),
        (Item("i", "C", "q", {"C#1": CLAUSE}, '{"answer": "cut off'), "malformed_output"),
        (item("ok", note="extra field"), "malformed_output"),
    ]
    for bad, reason in cases:
        result = judge_item(bad, ExplodingJudge(), 0.0)
        assert (result.passed, result.reason) == (False, reason)


def test_known_blind_spot_is_real():
    """The judge misses inverted obligations. The benchmark depends on this error being genuine."""
    assert verdict(
        "A payments bank shall not report loan pricing schedules within 14 hours of detection."
    ).passed


@pytest.mark.parametrize(
    ("role", "allowed"),
    [
        (Role.TUNER, {Split.TRAIN}),
        (Role.CALIBRATOR, {Split.VAL}),
        (Role.GATE, set()),
        (Role.ORACLE, {Split.TEST}),
    ],
)
def test_each_role_reads_only_its_own_labels(corpus, role, allowed):
    """INV-04"""
    for split in Split:
        if split in allowed:
            assert len(corpus.vault.read(role, split)[0]) == len(corpus.pools[split].items)
        else:
            with pytest.raises(LabelAccessError):
                corpus.vault.read(role, split)


def test_items_do_not_reveal_their_label(corpus):
    assert not {"truth", "kind", "label"} & set(vars(corpus.pools[Split.TEST].items[0]))


def test_splits_are_disjoint_and_reproducible(corpus):
    clauses = {s: {c for i in p.items for c in i.clauses.values()} for s, p in corpus.pools.items()}
    assert not clauses[Split.TRAIN] & clauses[Split.VAL]
    assert not clauses[Split.TRAIN] & clauses[Split.TEST]
    assert not clauses[Split.VAL] & clauses[Split.TEST]
    again = build_corpus()
    assert {s: pool_sha256(p) for s, p in again.pools.items()} == {
        s: pool_sha256(p) for s, p in corpus.pools.items()
    }
