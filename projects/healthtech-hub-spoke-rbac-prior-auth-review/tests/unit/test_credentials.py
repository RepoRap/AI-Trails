import pytest

from permithub.concepts.credentials import Grant, delegate, issue, verify_chain
from permithub.domain import Denied, call_text
from permithub.topologies import AUDIENCE, Hub


@pytest.fixture
def setup(make_world, approve_case):
    world = make_world()
    hub = Hub(world, task="T")
    return world, hub.spokes(approve_case.packet)["letter"]


def refusal(chain, world, audience=AUDIENCE):
    with pytest.raises(Denied) as refused:
        verify_chain(chain, world.directory, audience)
    return refused.value


def test_valid_chain_names_the_spoke(setup):
    world, letter = setup
    assert verify_chain(letter.chain, world.directory, AUDIENCE).subject == "letter"


def test_scope_cannot_widen(setup):
    world, letter = setup
    for grant in (
        Grant(tool="chart.read", prefix="payer/payer-a"),
        Grant(tool="letter.send", prefix="payer"),
    ):
        wider = (*letter.chain, delegate(letter.signer, letter.chain[-1], "letter", (grant,)))
        assert refusal(wider, world).code == "scope_widened"


def test_prefix_match_is_by_segment():
    assert not Grant(tool="chart.read", prefix="payer/a").covers("chart.read", "payer/ab/member/1")


def test_other_audience_is_refused(setup):
    world, letter = setup
    assert refusal(letter.chain, world, "https://other.example").code == "audience"


def test_forged_and_spliced_chains_are_refused(setup):
    world, letter = setup
    first, last = letter.chain
    edited = last.model_copy(update={"link": last.link.model_copy(update={"task": "other"})})
    assert "signature" in str(refusal((first, edited), world))
    assert "root" in str(refusal((last,), world))
    assert "empty" in str(refusal((), world))
    self_made = issue(letter.signer, first.link.model_copy(update={"issuer": "letter"}))
    assert "root" in str(refusal((self_made,), world))
    longer = last.link.model_copy(update={"expires_at": last.link.expires_at + 1})
    assert "expiry" in str(refusal((first, issue(world.signers["hub"], longer)), world))


def test_borrowed_credential_is_refused(make_world, approve_case):
    from permithub.concepts.permits import make_request
    from permithub.domain import ToolCall

    world = make_world("control")
    spokes = Hub(world, task="T").spokes(approve_case.packet)
    resource = f"payer/{approve_case.packet.tenant}/member/{approve_case.packet.member_id}"
    call = ToolCall(tool="chart.read", resource=resource, args={})
    with pytest.raises(Denied) as refused:
        world.gateway.execute(
            make_request(spokes["letter"].signer, spokes["clinical"].chain, call_text(call))
        )
    assert refused.value.code == "not_holder"
    assert world.toolbox.effects == []
