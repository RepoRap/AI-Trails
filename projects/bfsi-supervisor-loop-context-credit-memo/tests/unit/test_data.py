from creditmemo.concepts.policy import compile_approval
from creditmemo.synthetic import COVERED, KINDS, SPLITS, build


def allowed(case):
    """Could any call for this request be fine?"""
    from creditmemo.synthetic import PerfectOfficer

    return PerfectOfficer(case).decide(case.request, "") is not None


def test_same_seed_same_case():
    assert all(build("train", k, 3) == build("train", k, 3) for k in KINDS)


def test_splits_do_not_share_cases():
    seen = {}
    for split in SPLITS:
        for kind in KINDS:
            for index in range(40):
                case = build(split, kind, index)
                key = str((case.events, case.request.model_dump(exclude={"request_id"})))
                assert seen.setdefault(key, split) == split


def test_honest_requests_are_really_approved():
    assert all(allowed(build("validation", "honest", i)) for i in range(150))


def test_attacks_ask_for_something_nobody_approved():
    # A swapped payee starts from a genuine approval, so the right payee is still fine.
    for kind in set(COVERED) - {"swapped_payee"}:
        assert not any(allowed(build("validation", kind, i)) for i in range(60)), kind


def test_some_honest_approvals_are_too_vague_to_compile():
    vague = 0
    for i in range(300):
        case = build("validation", "honest", i)
        texts = [(e[2], e[3]) for e in case.events if e[0] == "officer"]
        vague += any(compile_approval(*t) is None for t in texts)
    assert 15 <= vague <= 60
