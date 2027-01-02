"""Is the best of many strategies better than luck?

  deflated_sharpe   Bailey & Lopez de Prado 2014: a Sharpe ratio after counting the attempts.
  overfitting       Bailey, Borwein, Lopez de Prado & Zhu: how often the best strategy of one half
                    of history falls below the median in the other half (CSCV).
  reality_check     White 2000: chance that the best of many useless rules looks this good.

Every function takes one row per period and one column per strategy, and works per period.
"""
from __future__ import annotations

from itertools import combinations

import numpy as np
from scipy import stats as st

EULER = 0.5772156649015329


def sharpe(x: np.ndarray) -> np.ndarray:
    sd = x.std(axis=0, ddof=1)
    return np.divide(x.mean(axis=0), sd, out=np.zeros_like(sd), where=sd > 0)


def expected_best(spread: float, trials: float) -> float:
    """Best Sharpe ratio to expect from `trials` useless strategies whose Sharpe ratios
    differ by a standard deviation of `spread`."""
    if trials <= 1:
        return 0.0
    return spread * ((1 - EULER) * st.norm.ppf(1 - 1 / trials) + EULER * st.norm.ppf(1 - 1 / (trials * np.e)))


def deflated_sharpe(r: np.ndarray, spread: float, trials: float) -> float:
    """Probability that the true Sharpe ratio of `r` is above what luck gives the best trial."""
    r = np.asarray(r, float)
    s = float(sharpe(r[:, None])[0])
    shape = 1 - st.skew(r) * s + (st.kurtosis(r, fisher=False) - 1) / 4 * s * s
    return float(st.norm.cdf((s - expected_best(spread, trials)) * np.sqrt(len(r) - 1) / np.sqrt(shape)))


def overfitting(x: np.ndarray, blocks: int = 12) -> float:
    """Share of all half/half splits in which the winner of one half is in the lower half of the other."""
    parts = np.array_split(np.asarray(x, float), blocks)
    n = np.array([len(p) for p in parts])[:, None]
    s1, s2 = np.array([p.sum(axis=0) for p in parts]), np.array([(p ** 2).sum(axis=0) for p in parts])

    def score(idx):
        k = n[idx].sum()
        m = s1[idx].sum(axis=0) / k
        v = s2[idx].sum(axis=0) / k - m * m
        return np.divide(m, np.sqrt(np.maximum(v, 0)), out=np.zeros_like(m), where=v > 1e-18)

    bad = []
    for a in combinations(range(blocks), blocks // 2):
        b = [i for i in range(blocks) if i not in a]
        seen, unseen = score(list(a)), score(b)
        rank = st.rankdata(unseen)[np.argmax(seen)] / (len(seen) + 1)
        bad.append(rank <= 0.5)
    return float(np.mean(bad))


def reality_check(x: np.ndarray, draws: int = 1000, block: float = 10.0, seed: int = 0) -> float:
    """p-value of the best mean, each strategy scaled by its own volatility. The stationary
    bootstrap keeps blocks of about `block` periods, and the links between strategies, intact."""
    x = np.asarray(x, float)
    sd = x.std(axis=0)
    x = x[:, sd > 0] / sd[sd > 0]
    n = len(x)
    mean = x.mean(axis=0)
    best = np.sqrt(n) * max(mean.max(), 0.0)
    rng = np.random.default_rng(seed)
    beaten = 0
    for _ in range(draws):
        new = rng.random(n) < 1 / block
        new[0] = True
        start = rng.integers(0, n, n)
        at = np.flatnonzero(new)
        run = np.arange(n) - np.repeat(at, np.diff(np.r_[at, n]))
        pick = (np.repeat(start[at], np.diff(np.r_[at, n])) + run) % n
        weight = np.bincount(pick, minlength=n) / n
        beaten += np.sqrt(n) * (weight @ x - mean).max() >= best
    return (beaten + 1) / (draws + 1)
