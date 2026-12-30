import numpy as np
import pandas as pd
import pytest

from apex.daily import join_seams, m1_to_daily, run, trend_trades, wanted_position

RULES = ("donchian_20_10", "momentum_63")


@pytest.fixture(scope="module")
def d():
    rng = np.random.default_rng(2)
    c = 100 + rng.normal(0, 1, 1200).cumsum() * 0.3
    o = np.r_[c[0], c[:-1]] + rng.normal(0, 0.05, 1200)
    return pd.DataFrame({"o": o, "h": np.maximum(o, c) + 0.1, "l": np.minimum(o, c) - 0.1, "c": c},
                        index=pd.bdate_range("2015-01-01", periods=1200))


@pytest.mark.parametrize("rule", RULES)
def test_no_lookahead(d, rule):
    full, part = run(d, rule, 0.0003)[0], run(d.iloc[:800], rule, 0.0003)[0]
    pd.testing.assert_frame_equal(full[full.exit < 800].reset_index(drop=True), part)
    assert len(part) > 10


@pytest.mark.parametrize("rule", RULES)
def test_daily_marks_add_up_to_closed_trades(d, rule):
    t, r = run(d, rule, 0.0)
    after_last = r.iloc[int(t.exit.iloc[-1]) + 1:].sum()
    same_day = r.iloc[int(t.exit.iloc[-1])] if len(t) else 0
    assert r.sum() - after_last == pytest.approx(t.r.sum(), abs=1.0 + abs(same_day))


def test_trend_is_found_and_stop_gap_is_paid():
    n = 60
    c = np.linspace(100, 160, n); o = np.r_[100, c[:-1]]
    e, x, atr = np.zeros(n, int), np.zeros(n, int), np.ones(n)
    e[5], x[20] = 1, 1
    t, _ = trend_trades(o, c + .1, o - .1, c, atr, e, x, 0.0, 2.0)
    assert t[0, 0] == 6 and t[0, 1] == 21 and t[0, 3] == pytest.approx((o[21] - o[6]) / 2)
    o2 = o.copy(); o2[10] = o[6] - 10
    t, _ = trend_trades(o2, np.maximum(o2, c), np.minimum(o2, c), c, atr, e, x * 0, 0.0, 2.0)
    assert t[0, 3] == pytest.approx(-5.0)


def test_day_ends_at_five_pm_new_york():
    ts = pd.date_range("2024-07-01 20:00", periods=240, freq="min", tz="UTC")   # 16:00-20:00 NY
    m = pd.DataFrame({"ts": ts, "open": 1.0, "high": 1.0, "low": 1.0, "close": np.arange(240.0)})
    out = m1_to_daily(m)
    assert list(out.index.strftime("%m-%d")) == ["07-02"] and out.n.iloc[0] == 180


def test_a_seam_removes_the_false_jump_and_keeps_real_moves(d):
    broken = d.copy()
    broken.iloc[600:, :4] /= 4
    fixed = join_seams(broken, (str(d.index[600].date()),))
    a, b = d.c.pct_change(), fixed.c.pct_change()
    keep = np.arange(len(d)) != 600
    np.testing.assert_allclose(a[keep][1:], b[keep][1:])
    assert abs(b.iloc[600]) < 0.02 and fixed.c.iloc[-1] == broken.c.iloc[-1]
