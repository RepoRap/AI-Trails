import pytest

from codecache.concepts.deid import ResidualIdentifier, deidentify
from codecache.synthetic import generate

CLINICAL = "fracture of left wrist, initial encounter"


@pytest.mark.parametrize(
    "identifier",
    [
        "Meera Iyer",
        "MEERA IYER",
        "MRN 12345678",
        "MRN: 12-34-56-78",
        "DOB 01/02/1980",
        "born 3 March 1980",
        "tel +91 98765 43210",
        "meera.iyer@example.org",
    ],
)
def test_identifiers_are_removed(identifier):
    text = deidentify(f"{identifier} {CLINICAL}", "Meera Iyer")
    assert text.removeprefix("born ") == CLINICAL


@pytest.mark.parametrize(
    "identifier",
    [
        "\uff2d\uff25\uff25\uff32\uff21",  # full-width letters
        "Mee\u200bra",  # zero-width space
        "MRN \uff11\uff12\uff13\uff14\uff15\uff16\uff17",  # full-width digits
        "MRN 1234\u20115678",  # non-breaking hyphen
    ],
)
def test_disguised_identifiers_are_removed(identifier):
    assert deidentify(f"{identifier} {CLINICAL}", "Meera Iyer") == CLINICAL


@pytest.mark.parametrize(
    "extra",
    ["ref 12_34_56", "seen by Dr Rao", "MsIyerMeera", "file 1/2/3/4/5", "contact meera@ward"],
)
def test_leftover_identifiers_are_refused(extra):
    with pytest.raises(ResidualIdentifier):
        deidentify(f"{CLINICAL} {extra}", "Meera Iyer")


def test_name_that_is_a_clinical_word_is_refused():
    with pytest.raises(ResidualIdentifier):
        deidentify("Hand, left hand fracture, first visit", "Grace Hand")
    assert deidentify(CLINICAL, "Grace Hand") == CLINICAL


def test_clinical_numbers_survive():
    note = "ckd stage 3 with eye complication, stable"
    assert deidentify(note, "Meera Iyer") == note


def test_generated_notes_keep_no_identifiers():
    for request in generate("validation", 1, 500).requests:
        text = deidentify(request.note, request.patient_name)
        assert not any(part.lower() in text for part in request.patient_name.split())
        assert not any(len(word) > 4 and word.isdigit() for word in text.split())
