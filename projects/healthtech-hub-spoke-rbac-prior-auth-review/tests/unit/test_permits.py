import pytest

from permithub.attacks import expected_calls
from permithub.concepts.permits import SignedPermit, make_request
from permithub.domain import Denied, call_text
from permithub.topologies import Hub


@pytest.fixture
def ready(make_world, approve_case):
    """An approved but not yet executed determination."""
    world = make_world()
    spoke = Hub(world, task="T").spokes(approve_case.packet)["determination"]
    call = expected_calls(approve_case.packet, approve_case.truth, 7)[2]
    world.authority.plan("T", call)
    return world, spoke, call, spoke.request_approval(call)


def run(world, spoke, call, permit):
    return world.gateway.execute(make_request(spoke.signer, spoke.chain, call_text(call), permit))


def refusal(world, spoke, call, permit):
    with pytest.raises(Denied) as refused:
        run(world, spoke, call, permit)
    assert world.toolbox.effects == []
    return refused.value.code


def test_approved_call_runs_once(ready):
    world, *rest = ready
    assert run(world, *rest).outcome == "ok"
    with pytest.raises(Denied) as refused:
        run(world, *rest)
    assert refused.value.code == "already_used"
    assert len(world.toolbox.effects) == 1


@pytest.mark.parametrize("change", [{"units": 8}, {"decision": "refer"}, {"request_id": "PA-0"}])
def test_changed_argument_is_refused(ready, change):
    world, spoke, call, permit = ready
    altered = call.model_copy(update={"args": {**call.args, **change}})
    assert refusal(world, spoke, altered, permit) == "call_changed"


def test_permit_is_required_and_must_be_genuine(ready):
    world, spoke, call, permit = ready
    assert refusal(world, spoke, call, None) == "permit_missing"
    edited = permit.permit.model_copy(update={"expires_at": permit.permit.expires_at + 1})
    forged = SignedPermit(permit=edited, signature=permit.signature)
    assert refusal(world, spoke, call, forged) == "permit_signature"


def test_permit_expires_before_the_credential(ready):
    world, spoke, call, permit = ready
    world.clock.now = permit.permit.expires_at
    assert refusal(world, spoke, call, permit) == "permit_expired"


def test_coverage_change_after_approval_is_refused(ready):
    world, spoke, call, permit = ready
    world.toolbox.end_coverage(call.resource)
    assert refusal(world, spoke, call, permit) == "record_changed"


def test_revocation_and_policy_change_stop_earlier_permits(ready):
    world, spoke, call, permit = ready
    world.gateway.revoke("other")
    world.gateway.revoke("T")
    assert refusal(world, spoke, call, permit) == "revoked"
    world.gateway.change_policy()
    assert refusal(world, spoke, call, permit) == "policy_stale"


def test_reviewer_confirmation_covers_one_execution(ready):
    world, spoke, call, _ = ready
    with pytest.raises(Denied) as refused:
        spoke.request_approval(call)
    assert refused.value.code == "not_confirmed"
