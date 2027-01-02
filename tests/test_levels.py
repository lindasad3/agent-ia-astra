"""Round-number events on artificial one-minute prices."""
import numpy as np
import pandas as pd

from apex import levels as lv

PIP = 0.0001


def minutes(seed=0, n=150_000, pull=0.0, spread=0.5):
    """A random walk in pips. With `pull`, the price goes on for 15 minutes after a new visit to ..00."""
    rng = np.random.default_rng(seed)
    step = rng.normal(0, 0.8, n)
    x, left, way = np.empty(n), 0, 0
    at = 11_030.0
    for t in range(n):
        new = at + step[t] + (pull * way if left > 0 else 0)
        left -= 1
        if np.floor(new / 100) != np.floor(at / 100):
            if left < -45:
                way = np.sign(new - at)
                left = 15
            elif left <= 0:
                left = 0
        x[t] = at = new
    c = x * PIP
    o = np.r_[c[0], c[:-1]]
    half = spread / 2 * PIP
    return pd.DataFrame({"bo": o - half, "bc": c - half, "ao": o + half, "ac": c + half},
                        pd.date_range("2024-01-01", periods=n, freq="min", tz="UTC"))


def t_value(x):
    return x.mean() / x.std() * np.sqrt(len(x))


def test_nothing_is_found_in_a_random_walk():
    d = minutes()
    for behind in (0, 5):
        e = pd.concat(lv.after(d, PIP, f, 15, behind) for f in (0, 50, 35))
        assert len(e) > 300 and abs(t_value(e.gross)) < 3


def test_a_planted_effect_is_found_only_at_its_level():
    d = minutes(1, pull=0.2)
    there, elsewhere = lv.after(d, PIP, 0, 15), lv.after(d, PIP, 50, 15)
    assert t_value(there.gross) > 4 and 1.5 < there.gross.mean() < 3.5
    assert abs(t_value(elsewhere.gross)) < 3


def test_visits_by_hand():
    price = np.array([95.0, 98, 101, 99, 101, 150, 199, 203, 99])
    minute = np.array([0, 1, 2, 3, 4, 5, 6, 7, 100])
    bars, side = lv.visits(price, minute, 100.0, 0.0, 60)
    assert bars.tolist() == [2, 7] and side.tolist() == [1, 1]        # repeats and the jump after a break do not count


def test_the_spread_is_measured_in_new_york_time():
    d = minutes(2, 5_000)
    evening = d.index.tz_convert("America/New_York").hour == 17
    d.loc[evening, "ac"] += 2 * PIP
    s = lv.spread_by_hour(d, PIP)
    assert s.idxmax() == 17 and abs(s[17] - 2.5) < 1e-6 and abs(s[9] - 0.5) < 1e-6
