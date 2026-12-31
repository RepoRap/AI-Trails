import numpy as np
import pytest

from codecache import config
from codecache.concepts.deid import deidentify
from codecache.concepts.surplus import CENTRES, BudgetPolicy, Ledger, affordable_bins, bin_of
from codecache.providers import RuleCoder
from codecache.synthetic import generate


@pytest.fixture(scope="module")
def served(embed):
    """Routes and true errors of the treatment on several validation streams."""
    rows = []
    for stream in range(6):
        policy, coder = BudgetPolicy(), RuleCoder()
        routes, wrong = [], []
        for request in generate("validation", stream, 3000).requests:
            text = deidentify(request.note, request.patient_name)
            vector, fresh = embed(text), coder.code(text)
            decision = policy.decide(request.request_id, text, vector)
            routes.append(decision.route)
            wrong.append(decision.route == "hit" and decision.cached != fresh)
            policy.learn(decision, text, vector, None if decision.route == "hit" else fresh)
        rows.append((routes, sum(wrong), policy))
    return rows


def test_audit_estimate_averages_out_to_served_errors(served):
    truth = sum(wrong for _, wrong, _ in served)
    estimate = sum(policy.ledger.from_audits for _, _, policy in served)
    noise = (truth * (1 + (1 - config.AUDIT_RATE) / config.AUDIT_RATE)) ** 0.5
    assert truth > 50
    assert abs(estimate - truth) < 2.5 * noise


def test_audit_share_is_a_fifth_of_would_be_reuse(served):
    routes = [r for rs, _, _ in served for r in rs]
    audits, hits = routes.count("audit"), routes.count("hit")
    assert abs(audits / (audits + hits) - config.AUDIT_RATE) < 0.02


def test_served_error_is_within_budget(served):
    assert sum(wrong for _, wrong, _ in served) / (6 * 3000) <= config.BUDGET


def test_starts_nearly_closed():
    policy = BudgetPolicy()
    assert CENTRES[policy.open_bins - 1] < config.TARGET_SHARE * config.BUDGET / 10
    assert CENTRES[policy.open_bins] >= config.TARGET_SHARE * config.BUDGET / 10


def test_more_audited_errors_never_open_more_bins():
    rng = np.random.default_rng(5)
    for _ in range(50):
        seen, labels = rng.uniform(0, 80, config.BINS), rng.uniform(0, 60, config.BINS)
        estimate = np.sort(rng.uniform(0, 0.4, config.BINS))
        opened = []
        for errors in range(0, 30, 3):
            ledger = Ledger(config.BUDGET)
            ledger.requests, ledger.audited_errors = 2000, errors
            limit = config.TARGET_SHARE * config.BUDGET * ledger.throttle()
            opened.append(affordable_bins(seen, labels, estimate, 3000, limit))
        assert opened == sorted(opened, reverse=True)
        assert opened[0] >= opened[-1]


def test_ledger_throttle():
    ledger = Ledger(0.02)
    ledger.requests = 1000
    assert ledger.throttle() == 1.0
    ledger.audited_errors = 5  # 20 errors against 15 allowed
    assert ledger.throttle() == pytest.approx(1 - 5 / (0.015 * 1500))
    ledger.audited_errors = 50
    assert ledger.throttle() == 0.25


def test_uncertain_bins_stay_closed():
    seen, estimate = np.full(config.BINS, 50.0), np.full(config.BINS, 0.05)
    few = affordable_bins(seen, np.zeros(config.BINS), estimate, 3000, 0.015)
    many = affordable_bins(seen, np.full(config.BINS, 1e9), estimate, 3000, 0.015)
    assert few < many == 22


def test_a_burst_of_wrong_answers_closes_bins(embed):
    policy, text = BudgetPolicy(), "left wrist fracture, first visit"
    vector = embed(text)

    def feed(start, answers):
        for i, fresh in enumerate(answers, start):
            decision = policy.decide(str(i), text, vector)
            policy.learn(decision, text, vector, None if decision.route == "hit" else fresh)
        return policy.open_bins

    opened = feed(0, ["A"] * 1500)
    # From here on the coder never gives the same answer twice.
    closed = feed(1500, [str(i) for i in range(1500)])
    assert opened > closed


@pytest.mark.parametrize(("risk", "expected"), [(0.0, 0), (1e-4, 0), (1.0, 47), (0.0101, 24)])
def test_bins(risk, expected):
    assert bin_of(risk) == expected


def test_trusted_identical_text_is_never_audited(embed):
    policy, text = BudgetPolicy(trust_identical=True), "left wrist fracture, first visit"
    policy.learn(policy.decide("0", text, embed(text)), text, embed(text), "A")
    assert {policy.decide(str(i), text, embed(text)).route for i in range(1, 100)} == {"hit"}
