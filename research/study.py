"""The evidence gate. Four questions, fixed before looking at any result:

  1. Do the section 2 hypotheses have a net edge?            (180 rule variants)
  2. Does dynamic management beat a fixed stop and target?   (6 exit policies)
  3. Does a LightGBM filter turn the rules profitable?       (walk-forward)
  4. What does the $400 account do under a given edge?       (Monte Carlo)

Design period 2020-01..2023-12; test period 2024-01 onwards. Writes results.json.

    python research/study.py
"""
from __future__ import annotations

import dataclasses
import itertools
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from apex import data, montecarlo as mc, strategies as sg          # noqa: E402
from apex.backtest import BASE, STRESSED, Market                   # noqa: E402
from apex.engine import POLICIES                                   # noqa: E402
from apex.risk import load_kernel                              # noqa: E402
from apex.stats import benjamini_hochberg, paired, summary         # noqa: E402

START = "2020-01"
SPLIT = pd.Timestamp("2024-01-01", tz="UTC")
TARGETS = (1.0, 2.0, 3.0)
OUT = Path(__file__).resolve().parent / "results.json"


def prepare(symbol):
    m1 = data.load(symbol, START)
    mkt = Market(symbol, m1)
    sig = {}
    for tf in sg.MAX_HOLD:
        b = sg.indicators(sg.resample(m1, tf), tf)
        for name in sg.STRATEGIES:
            sig[tf, name] = sg.signals(b, m1, name)
    return mkt, sig


def split(t):
    return t[t.time < SPLIT], t[t.time >= SPLIT]


def rules(mkt, sig):
    rows, rng = [], np.random.default_rng(7)
    for (tf, name), target in itertools.product(sig, TARGETS):
        s = sig[tf, name]
        a, b = split(mkt.run(s, target, sg.MAX_HOLD[tf], bar=tf))
        x = split(mkt.run(s, target, sg.MAX_HOLD[tf], bar=tf, costs=STRESSED))[1]
        coin = rng.choice([-1, 1], len(s))
        c = split(mkt.run(s, target, sg.MAX_HOLD[tf], bar=tf, direction=coin))[1]
        rows.append({"symbol": mkt.symbol, "tf": tf, "strategy": name, "target": target,
                     "design": summary(a), "test": summary(b), "stressed": summary(x),
                     "random": summary(c),
                     # Share of test trades whose stop fits a 0.01 lot inside a $15 budget.
                     "tradable": float((0.01 * b.risk * b.usd_per_unit <= 15).mean())})
    return rows


def policies(mkt, sig):
    """Same entries, different exits. Overlap allowed so that every policy sees every entry."""
    frames = []
    for (tf, name), s in sig.items():
        for p in POLICIES:
            t = mkt.run(s, 2.0, sg.MAX_HOLD[tf], bar=tf, policy=p, one_at_a_time=False)
            frames.append(t[["time", "day", "r", "cost_r"]].assign(
                key=[f"{mkt.symbol}{tf}{name}{i}" for i in t.index], policy=p, tf=tf))
    return pd.concat(frames)


def learned(mkt, sig):
    """LightGBM predicts net R of each candidate; trade only when the prediction is positive."""
    import lightgbm as lgb
    rows = []
    for tf in sg.MAX_HOLD:
        s = pd.concat([sig[k] for k in sig if k[0] == tf]).sort_index(kind="stable")
        s["code"] = s.strategy.map({n: i for i, n in enumerate(sg.STRATEGIES)})
        r = mkt.run(s, 2.0, sg.MAX_HOLD[tf], bar=tf, one_at_a_time=False)["r"].to_numpy()
        X = s[sg.FEATURES + ["code", "direction"]].to_numpy(float)
        pred = np.full(len(s), np.nan)
        for start in pd.date_range(pd.Timestamp("2022-01-01", tz=s.index.tz), s.index[-1], freq="6MS"):
            train = s.index < start - pd.Timedelta(days=4)      # longest hold, over a weekend
            test = (s.index >= start) & (s.index < start + pd.DateOffset(months=6))
            if test.any() and train.sum() > 500:
                m = lgb.train({"objective": "l2", "learning_rate": 0.03, "num_leaves": 15,
                               "min_data_in_leaf": 200, "feature_fraction": 0.7,
                               "bagging_fraction": 0.7, "bagging_freq": 1, "lambda_l2": 10,
                               "seed": 1, "num_threads": 1, "verbose": -1},
                              lgb.Dataset(X[train], r[train]), 150)
                pred[test] = m.predict(X[test])
        seen = ~np.isnan(pred)
        top = np.nanquantile(pred, 0.95)
        for label, pick in (("all candidates", seen), ("prediction > 0", seen & (pred > 0)),
                            ("top 5% of predictions", seen & (pred >= top))):
            t = mkt.run(s[pick], 2.0, sg.MAX_HOLD[tf], bar=tf)
            rows.append({"symbol": mkt.symbol, "tf": tf, "filter": label, "walk_forward": summary(t),
                         "test": summary(split(t)[1])})
        rows[-1]["ic"] = float(pd.Series(pred[seen]).corr(pd.Series(r[seen]), method="spearman"))
    return rows


def breakeven_accuracy(mkt):
    """How often must a direction call be right, just to pay the costs, per holding time?"""
    m1, inst = mkt.m1[mkt.m1.index >= SPLIT], mkt.inst
    mid = 0.5 * (m1.bc + m1.ac)
    h = m1.index.hour
    rows = []
    for hold in (5, 15, 30, 60, 240, 1440, 2880):
        later = mid.reindex(m1.index + pd.Timedelta(minutes=hold)).to_numpy()
        ok = (h >= 7) & (h < 20) & ~np.isnan(later)
        move = np.abs(later - mid.to_numpy())[ok].mean()
        commission = inst.commission / inst.usd_per_price_unit(float(mid.mean()))
        cost = (m1.ac - m1.bc)[ok].mean() + 2 * inst.slip_market + commission
        rows.append({"symbol": mkt.symbol, "hold": hold, "mean_move": move, "cost": cost,
                     "accuracy": 0.5 + cost / (2 * move)})
    return rows


def one_symbol(symbol):
    mkt, sig = prepare(symbol)
    m1 = mkt.m1
    hours = (m1.index.hour >= 7) & (m1.index.hour < 20)
    info = {"symbol": symbol, "bars": len(m1), "from": str(m1.index[0]), "to": str(m1.index[-1]),
            "median_spread_test": float((m1.ac - m1.bc)[hours & (m1.index >= SPLIT)].median()),
            "breakeven": breakeven_accuracy(mkt)}
    return info, rules(mkt, sig), policies(mkt, sig), learned(mkt, sig)


def section7_kernel():
    """The design's own limits, without the payout-driven daily profit stop added later."""
    k = load_kernel()
    k.limits = dataclasses.replace(k.limits, stop_after_day_profit=float("inf"))
    return k


def hypothetical(case):
    """2:1 payoff, four trades a day, one loss in a hundred gapping to -3R."""
    win, days = case
    return {"win": win, "edge_r": 3 * win - 1, "days": days,
            **mc.distribution(mc.coin(win, gap_prob=0.01), days, kernel=section7_kernel())}


def account(best_trades):
    cases = list(itertools.product((1 / 3, 0.40, 0.45, 0.50, 0.55, 0.60), (3, 20)))
    with ProcessPoolExecutor(4) as ex:
        out = {"hypothetical": list(ex.map(hypothetical, cases))}
    by_day = [g.r.to_numpy() for _, g in best_trades.groupby("day")]
    draw = lambda rng: by_day[rng.integers(len(by_day))]           # noqa: E731
    out["best_rule"] = {d: mc.distribution(draw, d, kernel=section7_kernel()) for d in (3, 20)}
    return out


def main():
    symbols = [s for s in data.POINT if (data.DATA_DIR / "m1" / s).exists()]
    with ProcessPoolExecutor(4) as ex:
        parts = list(ex.map(one_symbol, symbols))
    grid = [r for p in parts for r in p[1]]
    for period in ("design", "test", "stressed", "random"):
        keep = benjamini_hochberg(np.array([r[period]["p"] for r in grid]))
        for r, k in zip(grid, keep):
            r[period]["fdr"] = bool(k)

    pol = pd.concat([p[2] for p in parts]).set_index("key")
    management = []
    for tf in sg.MAX_HOLD:
        for label, mask in (("design", pol.time < SPLIT), ("test", pol.time >= SPLIT)):
            x = pol[(pol.tf == tf) & mask]
            base = x[x.policy == "fixed"]
            for name in POLICIES:
                q = x[x.policy == name]
                management.append({"tf": tf, "period": label, "policy": name, **summary(q),
                                   "std_r": q.r.std(), "vs_fixed": paired(base, q)})

    # The one variant an honest researcher would have picked on the design period.
    pick = max(grid, key=lambda r: np.nan_to_num(r["design"]["t"], nan=-99))
    m1 = data.load(pick["symbol"], START)
    b = sg.indicators(sg.resample(m1, pick["tf"]), pick["tf"])
    t = Market(pick["symbol"], m1).run(sg.signals(b, m1, pick["strategy"]), pick["target"],
                                       sg.MAX_HOLD[pick["tf"]], bar=pick["tf"], costs=BASE)
    result = {"data": [p[0] for p in parts], "rules": grid, "pick": pick,
              "management": management, "learned": [r for p in parts for r in p[3]],
              "account": account(split(t)[1])}
    OUT.write_text(json.dumps(result, indent=1, default=float))
    print("wrote", OUT)


if __name__ == "__main__":
    main()
