"""Round 6: currency factors from thirteen academic papers, judged by the papers' own tests.

    python -m apex.daily && python -m apex.data
    python research/round6.py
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
from apex import currency as fx, data, levels, validation as va     # noqa: E402

OUT = Path(__file__).resolve().parent / "round6.json"
START, SPLIT, YEAR = "2010-01-01", "2017-08-01", np.sqrt(252)
PIP = {"EURUSD": 0.0001, "GBPUSD": 0.0001, "USDJPY": 0.01}


def line(x: pd.Series) -> dict:
    s = float(va.sharpe(x.to_numpy()[:, None])[0]) * YEAR
    curve = x.cumsum()
    return {"sharpe": s, "t": s * np.sqrt(len(x) / 252), "return": x.mean() * 252, "volatility": x.std() * YEAR,
            "worst_fall": (curve.cummax() - curve).max(), "skew_monthly": x.resample("MS").sum().skew()}


def books(o, c, diff, cost=fx.COST, markup=fx.MARKUP):
    """Every strategy and the two councils. The councils see only results after these costs."""
    w = fx.positions(c, diff)
    x = {k: fx.profit(p, o, c, diff, cost, markup) for k, p in w.items()}
    for name, learn in (("council", False), ("learning_council", True)):
        w[name] = fx.combine(w, fx.council({k: x[k] for k in fx.BRAINS}, learn))
        x[name] = fx.profit(w[name], o, c, diff, cost, markup)
    return w, pd.DataFrame(x).loc[START:].iloc[:-1]


def family(x: pd.DataFrame, name: str | None = None) -> dict:
    a = x.to_numpy()
    s = va.sharpe(a)
    best = name or x.columns[s.argmax()]
    return {"strategies": x.shape[1], "best": best, "best_sharpe": float(s[x.columns.get_loc(best)] * YEAR),
            "median_sharpe": float(np.median(s) * YEAR), "reality_check_p": va.reality_check(a, 1000),
            "overfitting": va.overfitting(a), "deflated": va.deflated_sharpe(x[best].to_numpy(), s.std(ddof=1), x.shape[1])}


def rounds(symbol):
    d = data.load(symbol)
    out = {}
    for name, offsets in (("round", levels.ROUND), ("plain", levels.PLAIN)):
        for behind in (0, levels.BEYOND):
            for hold in levels.HOLD:
                e = pd.concat([levels.after(d, PIP[symbol], f, hold, behind) for f in offsets])
                m = e.gross.mean()
                se = np.sqrt(((e.gross - m).groupby(e.day).sum() ** 2).sum()) / len(e)
                out[f"{name}_{'behind' if behind else 'at'}_{hold}m"] = {"events": len(e), "pips": m, "t": m / se, "spread": e.spread.mean()}
    return symbol, out, levels.spread_by_hour(d, PIP[symbol]).to_dict()


def demo_years(x: pd.Series, account=25_000.0) -> dict:
    """What one year did to a $25,000 demo account, for a start in every month."""
    y = np.array([x[d: d + pd.DateOffset(years=1)].sum() for d in pd.date_range(x.index[0], x.index[-1] - pd.DateOffset(years=1), freq="MS")])
    return {"starts": len(y), "p5": account * np.quantile(y, .05), "median": account * np.median(y),
            "p95": account * np.quantile(y, .95), "share_positive": float((y > 0).mean())}


def main():
    o, c = fx.prices()
    diff = fx.differential(fx.rates(), c.index)
    w, x = books(o, c, diff)
    variants = {"no_costs": (0.0, 0.0), "costs_without_markup": (fx.COST, 0.0), "double_costs": (2 * fx.COST, 2 * fx.MARKUP)}
    other = {k: books(o, c, diff, *v)[1] for k, v in variants.items()}
    tech = fx.technical(c)
    t = pd.DataFrame({f"{a}{k}": fx.profit(s * p, o, c, diff) for k, p in tech.items() for a, s in (("", 1), ("not_", -1))}).loc[START:].iloc[:-1]
    old, new = t[t.index < SPLIT], t[t.index >= SPLIT]
    chosen = old.columns[va.sharpe(old.to_numpy()).argmax()]
    with ProcessPoolExecutor(3) as ex:
        lv = list(ex.map(rounds, PIP))
    everything = pd.concat([x, t], axis=1)
    out = {"from": START, "until": str(x.index[-1].date()),
           "strategies": {k: {**line(x[k]), "first_half": line(x[k][:SPLIT])["sharpe"], "second_half": line(x[k][SPLIT:])["sharpe"],
                              **{v: line(other[v][k])["sharpe"] for v in variants}} for k in x},
           "by_year": {k: x[k].groupby(x.index.year).sum().to_dict() for k in ("council", "learning_council")},
           "demo_year": demo_years(x["council"]),
           "paper_family": family(x), "council_after_all_attempts": family(everything, "council"),
           "technical": {"all": family(t), "first_half": family(old), "second_half": family(new),
                         "winner_of_first_half_later": {"rule": chosen, "before": line(old[chosen])["sharpe"], "after": line(new[chosen])["sharpe"]}},
           "correlation": x[list(fx.BRAINS)].corr().round(2).to_dict(),
           "round_numbers": {s: r for s, r, _ in lv}, "spread_by_new_york_hour": {s: h for s, _, h in lv}}
    OUT.write_text(json.dumps(out, indent=1, default=float))
    print("wrote", OUT)


if __name__ == "__main__":
    main()
