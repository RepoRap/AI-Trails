import pytest

from codecache.providers import FaultyCoder, RuleCoder
from codecache.topologies import STAGES, JournalError

NOTE = "fracture of left wrist, initial encounter"


class Crash(BaseException):
    """Stands for the process dying, so no handler may catch it."""


def crash_after(stage, count):
    seen = 0

    def hook(done):
        nonlocal seen
        seen += done == stage
        if done == stage and seen == count:
            raise Crash

    return hook


@pytest.mark.parametrize("enabled", [True, False])
@pytest.mark.parametrize("stage", STAGES)
def test_resume_after_any_stage(pipeline, notes, stage, enabled):
    whole_coder, broken_coder = RuleCoder(), RuleCoder()
    whole = pipeline("whole", whole_coder, innovation_enabled=enabled)
    expected = [whole.handle(r) for r in notes]
    broken = pipeline(
        "broken", broken_coder, innovation_enabled=enabled, after_stage=crash_after(stage, 1001)
    )
    with pytest.raises(Crash):
        for request in notes:
            broken.handle(request)
    broken.close()
    resumed = pipeline("broken", broken_coder, innovation_enabled=enabled)
    assert [resumed.handle(r) for r in notes] == expected
    assert broken_coder.calls == whole_coder.calls
    assert resumed.policy("north").state() == whole.policy("north").state()
    assert resumed.economics.report("north") == whole.economics.report("north")
    assert whole.economics.report("north")["from_cache"] > 100


def test_other_requests_may_arrive_before_a_crashed_one_is_retried(pipeline, notes):
    broken = pipeline("o", after_stage=crash_after("ingest", 100))
    with pytest.raises(Crash):
        for request in notes:
            broken.handle(request)
    broken.close()
    resumed = pipeline("o")
    for request in [*notes[100:200], notes[99]]:
        resumed.handle(request)
    state = resumed.policy("north").state()
    resumed.close()
    assert pipeline("o").policy("north").state() == state


def test_interrupted_pipeline_must_be_reopened(pipeline, ask):
    broken = pipeline("i", after_stage=crash_after("lookup", 1))
    with pytest.raises(Crash):
        broken.handle(ask(NOTE))
    with pytest.raises(JournalError):
        broken.handle(ask(NOTE))


def test_coder_outage_goes_to_a_person(pipeline, notes):
    coder = FaultyCoder(RuleCoder(), lambda call: call > 900)
    line = pipeline(coder=coder)
    results = [line.handle(r) for r in notes]
    late = results[1000:]
    assert {r.source for r in late} == {"cache", "human"}
    assert all(r.code is None and r.reason == "coder unavailable" for r in late if r.source == "human")
    report = line.economics.report("north")
    assert report["audits"] > 0
    assert report["from_cache"] == sum(r.source == "cache" for r in results)


def test_one_failed_call_is_retried(pipeline, ask):
    coder = FaultyCoder(RuleCoder(), lambda call: call == 1)
    line = pipeline(coder=coder)
    assert line.handle(ask(NOTE)).code == "SX-FRWR.LA"
    assert line.economics.report("north")["coder_calls"] == 2


def test_toggle_changes_only_the_reuse_rule(pipeline, notes):
    on, off = pipeline("on"), pipeline("off", innovation_enabled=False)
    for request in notes:
        on.handle(request)
        off.handle(request)
    assert on.economics.report("north")["audits"] > 0 == off.economics.report("north")["audits"]
    assert "open_bins" in on.policy("north").state()
    assert "threshold" in off.policy("north").state()


def test_journal_cannot_be_reopened_with_the_other_arm(pipeline, ask):
    pipeline("t").handle(ask(NOTE))
    with pytest.raises(JournalError):
        pipeline("t", innovation_enabled=False)


def test_unreadable_note_goes_to_a_person_and_is_not_cached(pipeline, ask):
    line = pipeline()
    result = line.handle(ask("patient feels unwell"))
    assert (result.source, result.reason) == ("human", "coder could not decide")
    assert line.policy("north").state()["entries"] == 0


def test_request_id_cannot_be_reused_for_another_note(pipeline, ask):
    line = pipeline()
    first = line.handle(ask(NOTE, request_id="x"))
    assert line.handle(ask(NOTE, request_id="x")) == first
    with pytest.raises(ValueError):
        line.handle(ask("sprain of left wrist, initial encounter", request_id="x"))
