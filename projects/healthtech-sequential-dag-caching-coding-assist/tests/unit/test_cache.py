import numpy as np
import pytest

from codecache import config
from codecache.concepts.cache import PerQueryPolicy, Store, ThresholdPolicy, uniform
from codecache.concepts.curves import Curve

LEFT = "left wrist fracture, first visit"
RIGHT = "right wrist fracture, first visit"


def test_other_side_is_never_proposed(embed):
    store = Store()
    store.put(LEFT, embed(LEFT), "SX-FRWR.LA")
    assert float(embed(LEFT) @ embed(RIGHT)) > 0.6
    assert store.nearest(RIGHT, embed(RIGHT)) is None
    assert store.nearest("lt wrist fracture, first visit", embed("lt wrist fracture, first visit"))[0] == 0


def test_identical_text_wins_and_gets_the_newest_answer(embed):
    store = Store()
    store.put(LEFT, embed(LEFT), "old")
    store.put(LEFT, embed(LEFT), "new")
    assert store.answers == ["new"]
    assert store.nearest(LEFT, embed(LEFT)) == (0, 1.0)


def test_store_grows_past_its_first_block():
    store, rng = Store(), np.random.default_rng(0)
    vectors = rng.normal(size=(200, config.DIMENSIONS))
    vectors /= np.linalg.norm(vectors, axis=1, keepdims=True)
    for i, v in enumerate(vectors):
        store.put(f"note {i}", v, str(i))
    assert [store.nearest("new", v)[0] for v in vectors] == list(range(200))


@pytest.mark.parametrize(("threshold", "route"), [(0.5, "hit"), (0.99, "miss")])
def test_threshold(embed, threshold, route):
    policy = ThresholdPolicy(threshold)
    policy.learn(policy.decide("a", LEFT, embed(LEFT)), LEFT, embed(LEFT), "SX-FRWR.LA")
    other = "left wrist fracture, first visit advised rest"
    assert policy.decide("b", other, embed(other)).route == route


def test_embedding_is_a_unit_vector_and_repeatable(embed):
    assert np.linalg.norm(embed(LEFT)) == pytest.approx(1.0)
    assert np.array_equal(embed(LEFT), embed(LEFT))
    assert not embed("").any()


def test_curve_learns_where_answers_go_wrong():
    curve, rng = Curve(200, 0.0), np.random.default_rng(1)
    for s in rng.uniform(0.6, 1.0, 200):
        curve.add(float(s), bool(s > 0.8))
    assert curve.risk(0.95) < 0.05 < 0.9 < curve.risk(0.65)


def test_caution_raises_risk():
    plain, careful = Curve(200, 0.0), Curve(200, 1.0)
    for curve in (plain, careful):
        for s, right in ((0.9, True), (0.8, False), (0.95, True), (0.7, False)):
            curve.add(s, right)
    assert careful.risk(0.9) > plain.risk(0.9)


def test_per_query_arm_needs_history_before_it_reuses(embed):
    policy, vector = PerQueryPolicy(), embed(LEFT)
    routes = []
    for i in range(400):
        decision = policy.decide(str(i), LEFT, vector)
        routes.append(decision.route)
        policy.learn(decision, LEFT, vector, None if decision.route == "hit" else "SX-FRWR.LA")
    assert "hit" not in routes[: config.PER_QUERY_MIN_LABELS]
    assert routes[200:].count("hit") > routes[:200].count("hit") > 0


def test_draws_are_uniform_and_independent_of_purpose():
    draws = np.array([uniform("audit", str(i)) for i in range(4000)])
    other = np.array([uniform("explore", str(i)) for i in range(4000)])
    assert abs(draws.mean() - 0.5) < 0.02
    assert abs(np.corrcoef(draws, other)[0, 1]) < 0.05
