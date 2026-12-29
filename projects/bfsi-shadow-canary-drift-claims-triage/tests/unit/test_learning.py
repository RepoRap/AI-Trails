import numpy as np

from canarywatch.concepts.learning import fit_logistic, learn_witness, locate_shift


def test_logistic_recovers_known_coefficients(rng):
    x = rng.standard_normal((20_000, 2))
    p = 1 / (1 + np.exp(-(1.5 * x[:, 0] - 0.5 * x[:, 1] - 1)))
    beta = fit_logistic(x, (rng.random(20_000) < p).astype(float), ridge=1e-3)
    assert np.allclose(beta, [1.5, -0.5, -1.0], atol=0.1)


def test_logistic_gradient_is_zero_at_the_solution(rng):
    x = rng.standard_normal((300, 3))
    y = (rng.random(300) < 0.3).astype(float)
    beta = fit_logistic(x, y, ridge=1.0)
    residual = y - 1 / (1 + np.exp(-(x @ beta[:-1] + beta[-1])))
    assert np.allclose(x.T @ residual - beta[:-1], 0, atol=1e-3)
    assert abs(residual.sum()) < 1e-3


def test_shift_start_and_column_are_found(rng):
    x = rng.standard_normal((400, 12))
    x[250:, 4] += 1.5
    split = locate_shift(x, max_columns=3, min_segment=15)
    assert abs(split.start - 250) <= 10
    assert 4 in split.columns


def test_search_respects_its_limits(rng):
    x = rng.standard_normal((60, 12))
    x[30:] += 3
    split = locate_shift(x, max_columns=3, min_segment=15)
    assert len(split.columns) == 3
    assert 15 <= split.start <= 45


def test_search_matches_a_direct_calculation(rng):
    x = rng.standard_normal((50, 4))
    x[20:, 1] += 1
    scores = {}
    for start in range(10, 41):
        gap = x[start:].mean(axis=0) - x[:start].mean(axis=0)
        scaled = np.sort(gap**2 * start * (50 - start) / 50)[::-1]
        scores[start] = max(np.cumsum(scaled[:2] - 2 * np.log(4)))
    assert locate_shift(x, 2, 10).start == max(scores, key=scores.get)


def test_witness_scores_shifted_claims_higher(rng):
    x = rng.standard_normal((400, 12))
    x[200:, 2] += 2
    witness = learn_witness(x, 3, 15, 1.0)
    values = witness(x)
    assert values[200:].mean() > values[:200].mean() + 0.3
    assert values.min() >= 0 and values.max() <= 1
