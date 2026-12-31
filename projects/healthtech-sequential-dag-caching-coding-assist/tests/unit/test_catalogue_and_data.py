import numpy as np
import pytest

from codecache.catalogue import CODE, all_codes, parse, side_of, valid_for
from codecache.concepts.deid import deidentify
from codecache.providers import RuleCoder, renamed
from codecache.synthetic import SCENARIOS, describe, generate


def test_every_code_survives_being_written_and_read():
    rng = np.random.default_rng(3)
    for code in sum(all_codes(), []):
        for habit in (0.0, 1.0):
            text = describe(code, rng, habit)
            assert parse(text) == code
            assert CODE.match(code) and valid_for(code, text)


@pytest.mark.parametrize(
    "text",
    [
        "fracture of wrist",
        "left and right wrist fracture, first visit",
        "t1dm t2dm stable no complications",
        "",
    ],
)
def test_incomplete_or_contradictory_notes_get_no_code(text):
    assert parse(text) is None


def test_without_is_not_read_as_with():
    assert parse("t2dm w/o complication, not controlled") == "SX-D2.0N"
    assert parse("t2dm w/ eye complication, well controlled") == "SX-D2.1C"


def test_side_must_match_the_note():
    text = "left wrist fracture, first visit"
    assert side_of(text) == "L"
    assert valid_for("SX-FRWR.LA", text)
    assert not valid_for("SX-FRWR.RA", text)
    assert not valid_for("anything", text)


def test_coder_mistakes_are_rare_repeatable_and_keep_the_side():
    stream = generate("validation", 2, 3000)
    texts = [deidentify(r.note, r.patient_name) for r in stream.requests]
    answers = [RuleCoder().code(t) for t in texts]
    assert answers == [RuleCoder().code(t) for t in texts]
    wrong = np.mean([a != c for a, c in zip(answers, stream.codes, strict=True)])
    assert 0.005 < wrong < 0.03
    assert all(valid_for(a, t) for a, t in zip(answers, texts, strict=True))


def test_silent_update_renames_about_a_fifth_of_codes():
    codes = sum(all_codes(), [])
    changed = [c for c in codes if renamed(c) != c]
    assert 0.1 < len(changed) / len(codes) < 0.3
    assert all(CODE.match(renamed(c)) for c in changed)


def test_scenarios_differ_only_after_the_change():
    base = generate("validation", 0, 200, "steady", 100)
    shifted = generate("validation", 0, 200, "lookalike_shift", 100)
    assert base.requests[:100] == shifted.requests[:100]
    assert shifted.family[100:].count("chronic") > base.family[100:].count("chronic")
    with pytest.raises(ValueError):
        generate("validation", 0, 1, "nope")
    assert len(SCENARIOS) == 4
