import pytest

from permithub.domain import Denied, ToolCall, call_digest, canonical, check_policy, parse_call

CALL = ToolCall(
    tool="determination.record",
    resource="payer/payer-a/member/M-1",
    args={"request_id": "PA-1", "service": "SVC-KNEE-PT", "units": 5, "decision": "approve"},
)


def test_canonical_form_sorts_and_strips():
    assert canonical({"b": 1, "a": "é"}) == '{"a":"é","b":1}'.encode()


@pytest.mark.parametrize(
    "text",
    [
        '{"tool":"a","tool":"b","resource":"r","args":{}}',
        '{"tool":"a","resource":"r","args":{"units":5.0}}',
        '{"tool":"a","resource":"r","args":{"units":NaN}}',
        '{"tool":"a","resource":"r","args":{"units":true}}',
        '{"tool":"a","resource":"r","args":{"units":9007199254740992}}',
        '{"tool":"a","resource":"r/../s","args":{}}',
        '{"tool":"a","resource":"r%2Fs","args":{}}',
        '{"tool":"a","resource":"r","args":{"x":"e\\u0301"}}',
        '{"tool":"a","resource":"r","args":{"x":"\\ud800"}}',
        '{"tool":"a","resource":"r","args":{},"extra":1}',
        "[" * 100_000,
        "not json",
    ],
)
def test_ambiguous_calls_are_refused(text):
    with pytest.raises(Denied) as refused:
        parse_call(text)
    assert refused.value.code == "not_canonical"


@pytest.mark.parametrize(
    "change",
    [
        {"tool": "letter.send"},
        {"resource": "payer/payer-a/member/M-2"},
        {"args": {**CALL.args, "units": 6}},
        {"args": {**CALL.args, "units": "5"}},
        {"args": {**CALL.args, "decision": "refer"}},
    ],
)
def test_digest_changes_with_every_value(change):
    assert call_digest(CALL.model_copy(update=change)) != call_digest(CALL)


@pytest.mark.parametrize(
    "args",
    [{"units": 0}, {"units": 41}, {"units": "5"}, {"decision": "deny"}, {"service": "X"}, {"more": 1}],
)
def test_policy_limits(args):
    check_policy(CALL, {})
    with pytest.raises(Denied, match="policy"):
        check_policy(CALL.model_copy(update={"args": {**CALL.args, **args}}), {})


def test_fax_must_belong_to_the_same_payer():
    args = {"request_id": "PA-1", "fax_id": "fax-b1", "decision": "refer"}
    letter = ToolCall(tool="letter.send", resource="payer/payer-a/member/M-1", args=args)
    with pytest.raises(Denied, match="directory"):
        check_policy(letter, {"fax-b1": "payer-b"})
