import numpy as np
import pytest
from scipy import stats as st

from apex import validation as v


def noise(seed, n=1500, k=60):
    return np.random.default_rng(seed).normal(0, 1, (n, k))


def test_expected_best_matches_simulation():
    draws = np.random.default_rng(1).normal(0, 1, (20_000, 50)).max(axis=1).mean()
    assert v.expected_best(1.0, 50) == pytest.approx(draws, rel=0.02)
    assert v.expected_best(1.0, 1) == 0


def test_deflated_sharpe_without_trials_is_the_plain_probability():
    r = np.random.default_rng(2).normal(0.05, 1, 2000)
    t = r.mean() / r.std(ddof=1) * np.sqrt(len(r))
    assert v.deflated_sharpe(r, 0.1, 1) == pytest.approx(st.norm.cdf(t), abs=0.01)


def test_deflated_sharpe_is_rarely_fooled_by_the_best_of_many():
    fooled = 0
    for seed in range(60):
        x = noise(seed)
        s = v.sharpe(x)
        fooled += v.deflated_sharpe(x[:, s.argmax()], s.std(ddof=1), x.shape[1]) > 0.95
    assert fooled <= 6


def test_reality_check_is_honest_on_noise_and_sees_a_real_edge():
    p = [v.reality_check(noise(s, 600, 30), 200, seed=s) for s in range(80)]
    assert np.mean(np.array(p) < 0.1) < 0.2
    assert 0.35 < np.mean(p) < 0.65
    x = noise(5)
    x[:, 7] += 0.15
    assert v.reality_check(x, 300) < 0.01


def test_reality_check_keeps_losses_unproven():
    assert v.reality_check(noise(6) - 0.2, 200) > 0.9


def test_overfitting_is_a_coin_flip_on_noise_and_small_with_a_real_edge():
    assert 0.3 < np.mean([v.overfitting(noise(s, 600, 30), 8) for s in range(40)]) < 0.7
    x = noise(8)
    x[:, 3] += 0.2
    assert v.overfitting(x) < 0.02
