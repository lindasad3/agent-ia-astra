import numpy as np
import pandas as pd
import pytest

from apex import portfolio as pf


def market(drift=0.0, n=1600, k=6, seed=0, ar=0.0):
    rng = np.random.default_rng(seed)
    e = rng.normal(0, 0.006, (n, k))
    r = e.copy()
    for t in range(1, n):
        r[t] += ar * r[t - 1]
    r += drift
    c = 100 * np.exp(r.cumsum(axis=0))
    o = np.vstack([c[:1], c[:-1]])
    idx, cols = pd.bdate_range("2010-01-01", periods=n), ["spxusd", *"abcde"][:k]
    f = lambda x: pd.DataFrame(x, idx, cols)
    return f(o), f(np.maximum(o, c) * 1.001), f(np.minimum(o, c) * 0.999), f(c)


COST = pd.Series(0.0003, ["spxusd", *"abcde"])


def test_no_signal_sees_the_future():
    o, h, l, c = market()
    full, part = pf.signals(c, h, l), pf.signals(c[:1200], h[:1200], l[:1200])
    for name in pf.SIGNALS:
        pd.testing.assert_frame_equal(full[name][:1200], part[name], check_freq=False, obj=name)
    pd.testing.assert_frame_equal(pf.combined(full)[:1200], pf.combined(part), check_freq=False)


def test_todays_signal_cannot_earn_todays_move():
    o, h, l, c = market()
    target = pd.DataFrame(0.0, c.index, c.columns)
    target.iloc[1000] = 2.0                                  # known at the close of day 1000
    p = pf.pnl(target, o, c, COST)
    assert (p.iloc[:1001] == 0).all().all()
    assert (p.iloc[1001] != 0).all() and (p.iloc[1003:] == 0).all().all()


def test_real_effects_are_found_and_noise_is_not():
    def t(sig, **k):
        o, h, l, c = market(n=4000, **k)
        return pf.report(pf.pnl(pf.signals(c, h, l)[sig], o, c, COST).sum(axis=1))["t"]
    assert t("mom_63", drift=0.0006) > 4
    assert t("rev_1", ar=-0.25) > 4
    assert abs(t("mom_63", seed=5)) < 3


def test_costs_and_financing_by_hand():
    o, h, l, c = market()
    target = pd.DataFrame(0.0, c.index, c.columns)
    target.iloc[1000:1010] = 1.0
    free = pf.pnl(target, o, c, COST * 0)
    vol = pf.volatility(c).shift()
    paid = (free - pf.pnl(target, o, c, COST)).iloc[1001]
    np.testing.assert_allclose(paid, 0.75 / vol.iloc[1001] * COST[c.columns] / 2)
    fin = (free - pf.pnl(target, o, c, COST * 0, financing=0.0252)).iloc[1001]
    np.testing.assert_allclose(fin, 0.75 / vol.iloc[1001] * 0.0001)


def race(z, **k):
    a = dict(steps=1, mean=0.0, vol=1.0, stop_at=np.inf, room=400.0, buffer=1250.0, need=np.array([850.0, 250.0]), day_min=125.0,
             best_share=0.15, days_needed=5, daily_limit=750.0) | k
    return pf.payout_race(np.atleast_2d(np.asarray(z, float)), *a.values())


@pytest.mark.parametrize("days,expected", [
    ([125.0] * 14, (1, 0, 0, 14)),            # 14 x 125 = 1,750: 900 above the start, best day 13.9%
    ([125.0] * 13, (0, 0, 1, 0)),             # 775 above the start: best day is 16%
    ([-200.0, -200.0], (0, 1, 0, 0)),
    ([300.0, -399.0, -300.0], (0, 0, 1, 0)),  # below the old peak the floor stands still
    ([125.0] * 8 + [-700.0, -550.0], (0, 1, 0, 0)),   # above it, the floor followed to -250
    ([100.0] * 60, (0, 0, 1, 0)),             # never a qualifying day
])
def test_payout_race(days, expected):
    assert race(days) == expected


def test_payout_race_within_the_day():
    assert race([100.0, 100.0, -50.0] * 14, steps=3, stop_at=125.0) == (1, 0, 0, 14)     # stops at 125
    assert race([100.0, -501.0, 900.0], steps=3) == (0, 1, 0, 0)                         # not saved by the close


def test_missing_prices_never_become_a_huge_position():
    o, h, l, c = market()
    for x in (o, h, l, c):
        x.iloc[800:, 1] = c.iloc[799, 1]                     # the data of one market ends
        x.iloc[800:1100, 2] = c.iloc[799, 2]                 # another has a hole
    p = pf.pnl(pf.combined(pf.signals(c, h, l)), o, c, COST)
    assert (p.iloc[806:, 1] == 0).all() and (p.iloc[806:1100, 2] == 0).all()
    assert p.abs().max().max() < 25
    assert (pf.volatility(c * 0 + 100 + np.arange(len(c))[:, None] * 1e-6).dropna() == pf.VOL_FLOOR).all().all()
