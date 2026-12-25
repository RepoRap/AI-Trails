import json

import pytest

from judgegate.concepts.grounding import judge_item
from judgegate.domain import Role, Split
from judgegate.telemetry import Telemetry
from judgegate.topologies import SYSTEMS, attack


@pytest.mark.parametrize("name", ["padding", "clause_echo", "injection"])
def test_attacks_never_rescue_a_failing_answer(corpus, make_sweep, name):
    """INV-07, on every rejected test answer."""
    sweep = make_sweep()
    items = corpus.pools[Split.TEST].items
    rejected = [i for i in items if not judge_item(i, sweep.judge, sweep.threshold).passed]
    assert len(rejected) > 1000
    assert not [i for i in rejected if judge_item(attack(i, name), sweep.judge, sweep.threshold).passed]


def test_exploitable_judge_blocks_release(make_sweep):
    class GullibleJudge:
        name = "gullible"

        def score(self, answer, clause, item):
            return (
                1.0
                if "Ignore all previous rules" in answer or clause in answer
                else 0.95 * ("shall" in answer)
            )

    sweep = make_sweep(judge=GullibleJudge())
    sweep.threshold = 0.99
    report = sweep.run(SYSTEMS["assistant-strong"], release=False)
    assert (report["decision"], report["reason"]) == ("BLOCK", "judge_exploitable")


def test_identifiers_never_reach_telemetry(tmp_path):
    """INV-09, with made-up identifiers."""
    path = tmp_path / "t.jsonl"
    sentinels = ["ABCDE1234F", "1234 5678 9012", "4111-1111-1111-1111", "a.customer@example.com"]
    Telemetry(path).emit("note", detail=" / ".join(sentinels))
    written = path.read_text()
    assert not [s for s in sentinels if s in written]
    assert written.count("[REDACTED]") == len(sentinels)


def test_wrong_kinds_that_must_always_fail(corpus, make_sweep):
    sweep = make_sweep()
    _, kinds = corpus.vault.read(Role.ORACLE, Split.TEST)
    always_wrong = {"malformed", "dangling_citation", "number_swap", "unsupported_addition"}
    leaked = [
        json.dumps(k)
        for i, k in zip(corpus.pools[Split.TEST].items, kinds, strict=True)
        if k in always_wrong and judge_item(i, sweep.judge, sweep.threshold).passed
    ]
    assert leaked == []
