"""Round 3: textbook daily trend following on 36 of the firm's markets, 2008 to March 2025.

  1. Do four standard rules have an edge after costs, in both halves of the history?
  2. Even if they do, can an Instant Standard account with $400 left be paid out with them?

    python -m apex.daily
    python research/round3.py
"""
from __future__ import annotations

import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from apex import daily                                             # noqa: E402
from apex.firm import PROGRAMS, payout_status                      # noqa: E402

RULES = ("donchian_20_10", "donchian_55_20", "momentum_63", "momentum_252")
SPLIT = pd.Timestamp("2016-08-01")                                 # middle of the history
OUT = Path(__file__).resolve().parent / "round3.json"
P, INITIAL, REMAINING = PROGRAMS["instant_standard"], 25_000.0, 400.0


def market(m):
    d, (symbol, _, _, cost) = daily.load(m), daily.MARKETS[m]
    rng = np.random.default_rng(sum(map(ord, m)))
    out = {}
    for rule in RULES:
        real = daily.wanted_position(d, rule)[0]
        # Control: same days, same exits, but the direction is a coin flip held for 20 days.
        flips = np.repeat(rng.choice([-1, 1], len(d) // 20 + 1), 20)[: len(d)]
        for label, mult, enter in (("base", 1, None), ("stressed", 2, None),
                                   ("random", 1, np.abs(real) * flips)):
            t, r = daily.run(d, rule, cost * mult, enter=enter)
            out[rule, label] = (t.assign(market=symbol), r.rename(symbol))
    return m, out


def monthly(series):
    """Equal risk in every market; statistics on monthly sums, which hardly overlap."""
    x = series.resample("MS").sum()
    t = x.mean() / (x.std() / np.sqrt(len(x)))
    return {"months": len(x), "r_per_year": x.mean() * 12, "t": t,
            "sharpe": x.mean() / x.std() * np.sqrt(12)}


def feasibility():
    """Dollars at risk with the smallest position (0.01 lot) and a stop of 2 daily ATRs."""
    usd = {"usd": 1.0, **{c: daily.load(c + "usd").c.iloc[-1] for c in ("eur", "gbp", "aud", "nzd")},
           **{c: 1 / daily.load("usd" + c).c.iloc[-1] for c in ("jpy", "chf", "cad")}}
    rows = {}
    for m, (symbol, contract, quote, _) in daily.MARKETS.items():
        if contract is None:                                       # not on the firm's page
            continue
        d = daily.load(m).tail(60)
        tr = np.maximum(d.h, d.c.shift()) - np.minimum(d.l, d.c.shift())
        rows[symbol] = float(0.01 * contract * usd[quote] * 2 * tr.tail(20).mean())
    return rows


def account(trades, risk, max_open):
    """Replay the real trade history on the account from every month start.
    Flattering: fractional lots, and floating losses never close the account."""
    p_buffer = P.overall_pct * INITIAL
    start = INITIAL - p_buffer + REMAINING
    ends = []
    for s in pd.date_range("2008-07-01", "2023-01-01", freq="MS"):
        w = trades[(trades.day >= s) & (trades.day < s + pd.DateOffset(years=2))].sort_values("day")
        open_, balance, floor, by_day, end = [], start, start - REMAINING, {}, "neither"
        for day, grp in w.groupby("day"):
            for x in sorted([o for o in open_ if o[0] <= day]):
                open_.remove(x)
                balance += x[1] * risk
                by_day[x[0]] = by_day.get(x[0], 0.0) + x[1] * risk
                floor = max(floor, balance - p_buffer)
                if balance <= floor:
                    end = "lost"
                    break
                if payout_status(P, INITIAL, balance, list(by_day.values())).eligible:
                    end = "payout"
                    break
            if end != "neither":
                break
            for row in grp.itertuples():
                if len(open_) < max_open:
                    open_.append((row.closed, row.r))
        ends.append(end)
    return {"risk": risk, "positions": max_open, "starts": len(ends),
            **{e: ends.count(e) / len(ends) for e in ("payout", "lost", "neither")}}


def main():
    with ProcessPoolExecutor(4) as ex:
        res = dict(ex.map(market, daily.MARKETS))
    out, book = {"rules": [], "min_lot_risk": feasibility()}, {}
    for rule in RULES:
        row = {"rule": rule}
        for label in ("base", "stressed", "random"):
            port = pd.concat([res[m][rule, label][1] for m in res], axis=1, sort=True).mean(axis=1)
            t = pd.concat([res[m][rule, label][0] for m in res], ignore_index=True)
            row[label] = {"all": monthly(port), "first": monthly(port[port.index < SPLIT]),
                          "second": monthly(port[port.index >= SPLIT]),
                          "trades": len(t), "mean_r": t.r.mean(), "win": (t.r > 0).mean(),
                          "days_held": t.days.median()}
            if label == "base":
                book[rule] = t
                per = pd.Series({m: res[m][rule, label][1].sum() for m in res})
                row["markets_positive"] = int((per > 0).sum())
                row["share_5r"], row["share_8r"] = (t.r >= 5).mean(), (t.r >= 8.34).mean()
        out["rules"].append(row)
    best = max(out["rules"], key=lambda r: r["base"]["all"]["t"])["rule"]
    out["best"] = best
    out["account"] = [account(book[best], *c) for c in ((15, 1), (25, 4), (50, 4))]
    OUT.write_text(json.dumps(out, indent=1, default=float))
    print("wrote", OUT)


if __name__ == "__main__":
    main()
