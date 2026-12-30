"""Round 4: trade like a systematic fund. 20 published signals, 36 markets, one risk budget.

  1. Does the combination have an edge after costs, in both halves of the history?
  2. Do models that learn the weights each year (ridge, gradient boosting) do better?
  3. Even with a real edge, how good must it be to get this account to a payout?

    python -m apex.daily
    python research/round4.py
"""
from __future__ import annotations

import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
from scipy import stats as st

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from apex import daily, portfolio as pf                            # noqa: E402
from apex.firm import PROGRAMS                                     # noqa: E402
from apex.stats import benjamini_hochberg                          # noqa: E402

OUT = Path(__file__).resolve().parent / "round4.json"
START, SPLIT, LEARN = "2010-01-01", pd.Timestamp("2016-08-01"), range(2013, 2026)
P, INITIAL, BALANCE, REMAINING = PROGRAMS["instant_standard"], 25_000.0, 24_150.0, 400.0


def panel():
    d = {m: daily.load(m) for m in daily.MARKETS}
    o, h, l, c = (pd.DataFrame({m: d[m][k] for m in d}).sort_index() for k in "ohlc")
    gap = c.isna()
    c = c.ffill()
    return tuple(x.where(~gap, c) for x in (o, h, l)) + (c, pd.Series({m: daily.MARKETS[m][3] for m in d}))


def score(target, o, c, cost, since=START):
    def book(**k):
        mult = k.pop("mult", 1.0)
        return pf.pnl(target, o, c, cost * mult, **k).loc[since:].sum(axis=1)
    b = book()
    return b, {"net": pf.report(b), "before_costs": pf.report(book(mult=0.0)),
               "double_costs": pf.report(book(mult=2.0)), "with_financing": pf.report(book(financing=0.02)),
               "first_half": pf.report(b[b.index < SPLIT]) if b.index[0] < SPLIT else None,
               "second_half": pf.report(b[b.index >= SPLIT])}


def learned(kind, sig, o, c):
    """Weights learned from the past only, refitted every January."""
    vol = pf.volatility(c)
    y = ((o.shift(-6) / o.shift(-1) - 1) / vol).clip(-10, 10)      # the five sessions after the decision
    x = np.stack([sig[s].to_numpy() for s in pf.SIGNALS], axis=-1)
    good = y.notna().to_numpy() & (np.abs(x).sum(axis=-1) > 0)
    out = pd.DataFrame(0.0, c.index, c.columns)
    for year in LEARN:
        first = c.index.searchsorted(pd.Timestamp(year, 1, 1))
        last = c.index.searchsorted(pd.Timestamp(year + 1, 1, 1))
        past = np.zeros_like(good)
        past[: first - 6] = good[: first - 6]                      # outcomes fully known by then
        a, b = x[past], y.to_numpy()[past]
        if kind == "ridge":
            w = np.linalg.solve(a.T @ a + 0.1 * len(a) * np.eye(a.shape[1]), a.T @ b)
            f = lambda q: q @ w
        else:
            model = lgb.train({"objective": "l2", "num_leaves": 8, "learning_rate": 0.03, "min_data_in_leaf": 2000,
                               "feature_fraction": 0.5, "bagging_fraction": 0.5, "bagging_freq": 1, "seed": 1,
                               "num_threads": 1, "deterministic": True, "verbosity": -1}, lgb.Dataset(a, b), 150)
            f = model.predict
        size = np.abs(f(a)).mean()
        block = x[first:last]
        out.iloc[first:last] = np.clip(f(block.reshape(-1, block.shape[-1])).reshape(block.shape[:2]) / size, -2, 2)
    return out


def smallest_book(c):
    """Dollars a typical day moves if every market is held at 0.01 lot, and by how much together."""
    usd = {"usd": 1.0, **{q: c[q + "usd"].iloc[-1] for q in ("eur", "gbp", "aud", "nzd")},
           **{q: 1 / c["usd" + q].iloc[-1] for q in ("jpy", "chf", "cad")}}
    per = {m: 0.01 * n * usd[q] * c[m].iloc[-1] * daily.load(m).c.pct_change().tail(250).std()
           for m, (_, n, q, _) in daily.MARKETS.items() if n}
    return {"markets": len(per), "each": {daily.MARKETS[m][0]: v for m, v in per.items()},
            "all_independent": float(np.sqrt(sum(v * v for v in per.values())))}


def race(sharpe):
    """Best payout chance over all sizes, for an edge that is steady and has no bad surprises."""
    rng = np.random.default_rng(7)
    steps = 24
    z = rng.standard_normal((4_000, 504 * steps), dtype=np.float32)             # two years
    need = np.array([INITIAL - BALANCE, P.min_profit_pct * INITIAL])
    rows = []
    for vol in (25, 40, 50, 60, 80, 100, 150):
        paid, lost, neither, days = pf.payout_race(z, steps, sharpe / np.sqrt(252) * vol / steps, vol / np.sqrt(steps),
                                                   P.min_day_pct * INITIAL, REMAINING, P.overall_pct * INITIAL, need, P.min_day_pct * INITIAL, P.consistency, P.min_days, P.daily_pct * INITIAL)
        rows.append({"daily_swing": vol, "payout": paid / len(z), "lost": lost / len(z),
                     "neither": neither / len(z), "days": days / paid if paid else None})
    return sharpe, rows


def coin_flip(seed, a):
    """The same sizes with random directions, held 20 days. Before costs its t must average 0
    with a spread near 1, or the yardstick itself is wrong."""
    target, o, c, cost = a
    rng = np.random.default_rng(seed)
    side = np.repeat(rng.choice([-1.0, 1.0], (len(c) // 20 + 1, c.shape[1])), 20, axis=0)[: len(c)]
    return {k: pf.report(pf.pnl(target.abs() * side, o, c, cost * m).loc[START:].sum(axis=1))["t"]
            for k, m in (("before_costs", 0.0), ("net", 1.0))}


def job(a):
    name, target, o, c, cost, since = a
    return (name, *score(target, o, c, cost, since))


def main():
    o, h, l, c, cost = panel()
    sig = pf.signals(c, h, l)
    main_target = pf.combined(sig)
    with ProcessPoolExecutor(4) as ex:
        flips = list(ex.map(coin_flip, range(40), [(main_target, o, c, cost)] * 40))
        learn = {k: ex.submit(learned, k, sig, o, c) for k in ("ridge", "boosting")}
        races = [ex.submit(race, s) for s in (0.0, 0.5, 1.0, 1.5, 2.0, 3.0, 4.0)]
        learn = {k: v.result() for k, v in learn.items()}
        jobs = [("combined", main_target, o, c, cost, START), ("combined_since_2013", main_target, o, c, cost, "2013-01-01")]
        jobs += [(k, t, o, c, cost, "2013-01-01") for k, t in learn.items()]
        jobs += [(s, sig[s], o, c, cost, START) for s in pf.SIGNALS]
        res = {n: (b, r) for n, b, r in ex.map(job, jobs)}
        races = dict(r.result() for r in races)
    p = np.array([st.norm.sf(res[s][1]["net"]["t"]) for s in pf.SIGNALS])
    out = {"markets": c.shape[1], "until": str(c.index[-1].date()),
           "portfolios": {k: res[k][1] for k in ("combined", "combined_since_2013", *learn)},
           "coin_flips": {k: {"mean_t": np.mean([f[k] for f in flips]), "sd_t": np.std([f[k] for f in flips], ddof=1)}
                          for k in flips[0]},
           "signals": {s: res[s][1] for s in pf.SIGNALS},
           "signals_significant": int(benjamini_hochberg(p).sum()),
           "by_year": res["combined"][0].groupby(res["combined"][0].index.year).sum().to_dict(),
           "smallest_book": smallest_book(c), "race": {str(k): v for k, v in races.items()}}
    OUT.write_text(json.dumps(out, indent=1, default=float))
    print("wrote", OUT)


if __name__ == "__main__":
    main()
