"""The agent's brains, memory and council, checked through the replay."""
import shutil

import numpy as np
import pandas as pd
import pytest

from apex import agent
from apex.stats import summary

pytestmark = pytest.mark.skipif(not shutil.which("g++"), reason="needs g++")


@pytest.fixture(scope="module")
def binary(tmp_path_factory):
    return agent.compile_replay(tmp_path_factory.mktemp("agent"))


def bars(seed=0, n=24_000, trend=0.0, spread=0.00005):
    rng = np.random.default_rng(seed)
    hours = pd.date_range("2016-01-04", periods=n * 2, freq="h")
    hours = hours[hours.day_of_week < 5][:n]
    side = np.repeat(rng.normal(0, trend, n // 100 + 1), 100)[:n]
    steps = 0.0005 * (rng.normal(0, 1, (n, 12)) + side[:, None])
    path = 1.1 * np.exp(steps.cumsum().reshape(n, 12))
    o = np.r_[1.1, path[:-1, -1]]
    return pd.DataFrame({"ny": (hours - pd.Timestamp("1970-01-01")) // pd.Timedelta(seconds=1), "o": o,
                         "h": np.maximum(o, path.max(1)), "l": np.minimum(o, path.min(1)), "c": path[:, -1], "spread": spread})


def run(binary, b, mode=0):
    return agent.replay(binary, agent.text(b), mode)


def test_no_decision_uses_the_future(binary):
    a, b = bars(1), bars(2)
    full = run(binary, {"EURUSD": a, "GBPUSD": b})
    part = run(binary, {"EURUSD": a[:12_000], "GBPUSD": b[:12_000]})
    assert len(part) > 100
    pd.testing.assert_frame_equal(full[full.closed <= part.closed.max()].head(len(part)).reset_index(drop=True), part)


def test_finds_real_trends_and_nothing_in_noise(binary):
    real = summary(run(binary, {"EURUSD": bars(3, trend=0.15)}))
    noise = [summary(run(binary, {"EURUSD": bars(s)}))["t"] for s in range(4, 10)]
    assert real["t"] > 4 and real["mean_r"] > 0.1
    assert max(noise) < 2.5


def test_learns_which_brains_to_trust(binary):
    b = {"EURUSD": bars(3, trend=0.15)}
    council, everyone = run(binary, b), run(binary, b, mode=2)
    assert council.r.mean() > everyone.r.mean()
    followers = everyone[everyone.brain.isin([0, 1])].r.mean()
    fader = everyone[everyone.brain == 7].r.mean()
    assert followers > 0 > fader
    assert (council.brain == 7).mean() < 0.05


def test_no_trade_over_the_weekend_or_longer_than_two_days(binary):
    t = run(binary, {"EURUSD": bars(5)})
    assert (t.closed - t.opened).max() <= pd.Timedelta(hours=48)
    assert (t.opened.dt.isocalendar().week == t.closed.dt.isocalendar().week).all()
    assert t.opened.dt.hour.between(3, 14).all()


def test_costs_by_hand(binary):
    """With no movement at all a trade can only lose its spread, slippage and commission."""
    b = bars(6)
    cheap, dear = run(binary, {"EURUSD": b}, 2), run(binary, {"EURUSD": b.assign(spread=0.0003)}, 2)
    assert dear.r.mean() < cheap.r.mean() - 0.03
