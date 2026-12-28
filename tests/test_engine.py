import numpy as np
import pandas as pd
import pytest

from apex.engine import POLICIES, simulate


def run(mid, d=1, sd=1.0, tr=2.0, spread=0.0, policy="fixed", hold=1000, slip=(0.0, 0.0),
        mult=1.0, entry=(0,), one=True, hl=None):
    """`mid` is a list of closes (open = previous close) or explicit (o,h,l,c) rows."""
    rows = []
    prev = mid[0] if not isinstance(mid[0], tuple) else None
    for x in mid:
        rows.append(x if isinstance(x, tuple) else (prev, max(prev, x), min(prev, x), x))
        prev = x if not isinstance(x, tuple) else x[3]
    a = np.array(rows, float).T
    b, k = [x - spread / 2 for x in a], [x + spread / 2 for x in a]
    n = len(entry)
    return simulate(*b, *k, np.arange(len(rows), dtype=np.int64), np.array(entry, np.int64),
                    np.full(n, d, np.int64), np.full(n, sd), tr, hold,
                    np.full(n, 10**9, np.int64), POLICIES[policy], *slip, mult, one)


def test_long_target_and_stop():
    assert run([100, 101, 102.5])[0, 2] == pytest.approx(2.0)
    assert run([100, 99.5, 98.9])[0, 2] == pytest.approx(-1.0)


def test_short_mirrors_long():
    up = [100, 100.4, 101.3, 100.9, 102.4]
    down = [200 - x for x in up]
    for p in POLICIES:
        assert run(up, 1, policy=p, spread=0.1)[0, 2] == pytest.approx(
            run(down, -1, policy=p, spread=0.1)[0, 2])


def test_stop_wins_when_both_touched_in_one_bar():
    assert run([(100, 100, 100, 100), (100, 103, 98, 101)])[0, 2] == pytest.approx(-1.0)


def test_gap_through_stop_fills_at_open():
    assert run([(100, 100, 100, 100), (97, 97, 96, 96)])[0, 2] == pytest.approx(-3.0)


def test_flat_price_costs_exactly_spread_and_slippage():
    r = run([100.0] * 5, sd=5, spread=0.2, slip=(0.01, 0.02))[0]
    assert r[2] == pytest.approx(-0.2 - 0.02)
    assert r[3] + r[4] == pytest.approx(0.22)


def test_spread_stress_scales_cost():
    r = run([100.0] * 5, sd=5, spread=0.2, mult=1.5)[0]
    assert r[2] == pytest.approx(-0.3)
    assert r[3] == pytest.approx(0.3)


def test_breakeven_and_partial():
    path = [100, 101.2, 100.5, 99.0]
    assert run(path, policy="fixed", tr=5)[0, 2] == pytest.approx(-1.0)
    assert run(path, policy="breakeven", tr=5)[0, 2] == pytest.approx(0.0)
    assert run(path, policy="partial", tr=5)[0, 2] == pytest.approx(0.5)


def test_trail_never_moves_the_stop_back():
    assert run([100, 103, 102.5, 101.0], policy="trail")[0, 2] == pytest.approx(2.0)


def test_time_exit_and_no_overlap():
    r = run([100.0] * 10, hold=3, entry=(0, 1, 5))
    assert r[0, 1] == 2 and r[1, 0] == 0 and r[2, 0] == 1


def test_no_edge_on_a_random_walk():
    """With no costs, no policy can make money from a coin flip."""
    rng = np.random.default_rng(0)
    # 60 ticks per minute so that intrabar paths are realistic.
    x = 1000 + rng.normal(0, 0.02, (120_000, 60)).cumsum().reshape(120_000, 60)
    rows = [(a[0], a.max(), a.min(), a[-1]) for a in x]
    a = np.array(rows).T
    e = np.arange(20, 119_000, 40, dtype=np.int64)
    for name, pol in POLICIES.items():
        r = simulate(*a, *a, np.arange(120_000), e, np.ones(len(e), np.int64),
                     np.full(len(e), 0.6), 2.0, 240, np.full(len(e), 10**9), pol,
                     0.0, 0.0, 1.0, False)[:, 2] / 0.6
        t = r.mean() / (r.std() / np.sqrt(len(r)))
        assert abs(t) < 3.5, (name, r.mean(), t)


def test_a_planted_edge_is_found():
    """Positive control. Over 30 minutes this series moves 4.4 pips on average and a trade
    costs 0.9, so 80% accuracy must be clearly profitable and a coin flip must lose."""
    from apex.backtest import Market
    from apex.stats import summary
    rng = np.random.default_rng(3)
    n = 60_000
    x = 1.1 + rng.normal(0, 0.0001, n).cumsum()
    t0 = pd.date_range("2024-01-01", periods=n, freq="min", tz="UTC")
    o = np.r_[x[0], x[:-1]]
    bars = {"o": o, "h": np.maximum(o, x), "l": np.minimum(o, x), "c": x}
    m1 = pd.DataFrame({s + k: v + (0.00001 if s == "a" else -0.00001)
                       for s in "ba" for k, v in bars.items()}, index=t0)
    e = np.arange(400, n - 100, 60)
    e = e[(t0[e].hour > 7) & (t0[e].hour < 19)]
    future = np.sign(x[e + 30] - x[e])
    d = np.where(rng.random(len(e)) < 0.8, future, -future)
    sig = pd.DataFrame({"entry": e, "direction": d, "stop": 0.0010}, index=t0[e])
    good = summary(Market("EURUSD", m1).run(sig, 2.0, 30))
    coin = summary(Market("EURUSD", m1).run(sig, 2.0, 30, direction=rng.choice([-1, 1], len(e))))
    assert good["t"] > 3 and good["mean_r"] > 0
    assert coin["mean_r"] < 0 and abs(coin["gross_r"]) < 0.08
