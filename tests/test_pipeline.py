import numpy as np
import pandas as pd
import pytest

from apex import strategies as sg
from apex.data import ticks_to_m1
from apex.montecarlo import coin, distribution, play
from apex.risk import load_kernel
from apex.stats import benjamini_hochberg, summary


@pytest.fixture(scope="module")
def m1():
    rng = np.random.default_rng(5)
    t = pd.date_range("2024-01-01", periods=60 * 24 * 40, freq="min", tz="UTC")
    t = t[t.day_of_week < 5]
    c = 1.1 + rng.normal(0, 0.0001, len(t)).cumsum()
    o = np.r_[c[0], c[:-1]]
    hi, lo = np.maximum(o, c) + 0.00003, np.minimum(o, c) - 0.00003
    return pd.DataFrame({s + k: v + q for s, q in (("b", -1e-5), ("a", 1e-5))
                         for k, v in zip("ohlc", (o, hi, lo, c))}, index=t)


@pytest.mark.parametrize("tf", sg.MAX_HOLD)
@pytest.mark.parametrize("name", sg.STRATEGIES)
def test_no_lookahead(m1, tf, name):
    """Deleting the future must not change any past signal."""
    full = sg.signals(sg.indicators(sg.resample(m1, tf), tf), m1, name)
    cut = m1.index[len(m1) * 2 // 3].normalize() + pd.Timedelta(hours=14)
    past = m1[m1.index < cut]
    part = sg.signals(sg.indicators(sg.resample(past, tf), tf), past, name)
    cols = ["direction", "stop", "entry", *sg.FEATURES]
    pd.testing.assert_frame_equal(full.loc[full.index < cut, cols], part[cols])
    assert len(part) > 0 or tf == 60


def test_entry_is_the_first_minute_after_the_signal(m1):
    s = sg.signals(sg.indicators(sg.resample(m1, 5), 5), m1, "momentum")
    assert (m1.index[s.entry] == s.index).all()       # bars are stamped by open time
    b = sg.resample(m1, 5)
    t = b.index[10]
    last = m1[m1.index < t].iloc[-1]
    assert b.c.loc[t] == pytest.approx((last.bc + last.ac) / 2)


def test_ticks_to_m1_keeps_sides_apart_and_drops_bad_quotes():
    t = pd.to_datetime(["2024-01-01 00:00:01", "2024-01-01 00:00:30", "2024-01-01 00:00:40",
                        "2024-01-01 00:02:00"], utc=True)
    ticks = pd.DataFrame({"timestamp": t, "bid": [100, 102, 105, 101], "ask": [101, 104, 99, 103]})
    m = ticks_to_m1(ticks, 100)
    assert list(m.index.minute) == [0, 2]              # an empty minute is absent, not invented
    assert m.iloc[0][["bo", "bh", "bc", "ah", "n"]].tolist() == [1.0, 1.02, 1.02, 1.04, 2]


def test_day_clustering_is_stricter_than_independent_trades():
    day = np.repeat(pd.date_range("2024-01-01", periods=50), 10)
    r = np.repeat(np.random.default_rng(0).normal(0.1, 1, 50), 10)      # ten copies a day
    s = summary(pd.DataFrame({"r": r, "day": day, "cost_r": 0.0}))
    assert s["t"] < 0.4 * r.mean() / (r.std() / np.sqrt(500))


def test_benjamini_hochberg():
    assert benjamini_hochberg(np.array([.001, .02, .9, np.nan])).tolist() == [True, True, False, False]


def test_account_days_respect_two_loss_rule():
    pnl = play(load_kernel(), [np.array([-1, -1, 2, 2]), np.array([2])])
    assert pnl[0] == pytest.approx(-28.34) and pnl[1] > 0


def test_simulation_is_reproducible():
    assert distribution(coin(.5), 3, sims=50) == distribution(coin(.5), 3, sims=50)
