"""The currency strategies, and the MT5 agent's copy of them."""
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from apex import currency as fx
from tests.mt5.translate import translate

ROOT = Path(__file__).parent.parent
NAMES = list(fx.PAIRS)


def market(seed=0, n=1700, drift=0.0):
    rng = np.random.default_rng(seed)
    days = pd.bdate_range("2015-01-01", periods=n)
    calm = np.repeat(rng.choice([0.6, 1.0, 1.8], n // 40 + 1), 40)[:n, None]
    c = pd.DataFrame(np.exp((rng.normal(0, 0.006, (n, 7)) * calm + drift).cumsum(axis=0)), days, NAMES)
    o = c.shift().fillna(1.0) * np.exp(rng.normal(0, 0.0005, (n, 7)))
    return o, c


def rates(c, values=(0.02, 0.03, 0.045, 0.04, 0.01, -0.02, -0.01)):
    return pd.DataFrame(np.tile(values, (len(c), 1)), c.index, NAMES)


def test_no_decision_uses_the_future():
    o, c = market()
    d = rates(c)
    cut = 1100
    for k, w in fx.positions(c, d).items():
        part = fx.positions(c[:cut], d[:cut])[k]
        pd.testing.assert_frame_equal(w[: cut - 1], part[: cut - 1], obj=k)      # the last day cannot know it ends a month
    x = {k: fx.profit(w, o, c, d) for k, w in fx.positions(c, d).items()}
    full = fx.council(x, True)
    changed = {k: v.where(v.index < c.index[cut], 9.9) for k, v in x.items()}
    pd.testing.assert_frame_equal(full[: cut + 1], fx.council(changed, True)[: cut + 1])


def test_profit_by_hand():
    days = pd.bdate_range("2024-01-01", periods=4)
    o = pd.DataFrame({"EUR": [1.0, 1.0, 1.1, 1.1]}, days)
    w = pd.DataFrame({"EUR": [1.0, 0.0, 0.0, 0.0]}, days)
    d = pd.DataFrame({"EUR": [0.0252] * 4}, days)
    got = fx.profit(w, o, o, d, cost=0.002, markup=0.0126)
    assert got.tolist() == pytest.approx([0, 0.1 + 0.0001 - 0.001 - 0.00005, -0.001, 0])


def test_carry_holds_the_highest_rates_and_steps_aside_in_fear():
    _, c = market(1)
    w = fx.positions(c, rates(c))
    last = w["carry"].iloc[-1]
    assert last.to_dict() == {"EUR": 0, "GBP": 0, "AUD": .5, "NZD": .5, "CAD": 0, "CHF": -.5, "JPY": -.5}
    afraid = fx.fear(c)
    assert afraid.sum() > 50
    assert (w["calm_carry"][afraid] == 0).all().all()


def test_momentum_earns_when_trends_exist():
    o, c = market(2, drift=np.linspace(-0.001, 0.001, 7))
    x = fx.profit(fx.positions(c, rates(c) * 0)["momentum_1"], o, c, rates(c) * 0)
    assert x.mean() / x.std() * np.sqrt(252) > 1


def test_rates_count_only_after_they_are_known():
    days = pd.date_range("2024-01-01", periods=5)
    r = pd.DataFrame({k: 1.0 for k in fx.BANKS}, days)
    r.loc[days[2]:, "EUR"] = 3.0
    assert fx.differential(r, days).EUR.fillna(0).tolist() == [0, 0, 0, 0.02, 0.02]


@pytest.mark.skipif(not shutil.which("g++"), reason="needs g++")
@pytest.mark.parametrize("seed", [3, 4])
def test_the_mt5_agent_decides_the_same(tmp_path, seed):
    (tmp_path / "MacroCore.mqh.inc").write_text(translate(ROOT / "mt5/RiskGuard/MacroCore.mqh"))
    subprocess.run(["g++", "-std=c++17", "-O2", "-w", f"-I{tmp_path}", f"-I{ROOT / 'tests/mt5'}",
                    str(ROOT / "tests/mt5/macro_core.cpp"), "-o", str(tmp_path / "core")], check=True)
    o, c = market(seed)
    d = rates(c)
    last = 45                                          # two month ends
    seconds = (c.index - pd.Timestamp("1970-01-01")) // pd.Timedelta(seconds=1)
    rows = np.column_stack([o.to_numpy(), c.to_numpy()])
    text = f"{len(c)} {last} " + " ".join(f"{v:.17g}" for v in d.iloc[0]) + "\n"
    text += "\n".join(f"{t} " + " ".join(f"{v:.17g}" for v in r) for t, r in zip(seconds, rows))
    out = subprocess.run([str(tmp_path / "core")], input=text, capture_output=True, text=True, check=True).stdout
    got = np.array([line.split() for line in out.splitlines()], float)
    w = fx.positions(c, d)
    share = fx.council({k: fx.profit(w[k], o, c, d) for k in fx.BRAINS}, False)
    want = fx.combine(w, share)
    at = slice(len(c) - last - 1, len(c) - 1)
    assert got[:, 0].tolist() == seconds[at].tolist()
    assert got[:, 1].astype(bool).tolist() == fx.fear(c)[at].tolist()
    np.testing.assert_allclose(got[:, 9:], share[list(fx.BRAINS)][at], atol=1e-9)
    np.testing.assert_allclose(got[:, 2:9], want[at], atol=1e-9)
    assert np.abs(got[:, 2:9]).sum() > 1
