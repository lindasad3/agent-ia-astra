"""Round 5: the self-learning agent itself, replayed on ten years of real prices.

    python -m apex.data
    python research/round5.py
"""
from __future__ import annotations

import json
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from apex import agent                                             # noqa: E402
from apex.stats import summary                                     # noqa: E402

OUT = Path(__file__).resolve().parent / "round5.json"
LEARNED = "2018-01-01"                                             # 2016 and 2017 are only for learning


def demo(t: pd.DataFrame, start: pd.Timestamp, months=12) -> float:
    """Dollars after a year on a $25,000 demo account under RiskGuard's limits."""
    x, peak, lost_today, day, open_ = 0.0, 0.0, 0, None, []
    w = t[(t.opened >= start) & (t.opened < start + pd.DateOffset(months=months))].sort_values("opened")
    day_pnl = {}
    for row in w.itertuples():
        for o in sorted(o for o in open_ if o[0] <= row.opened):
            open_.remove(o)
            d = (o[0] + pd.Timedelta(hours=7)).normalize()
            if d != day:
                day, lost_today = d, 0
            x += o[1]
            day_pnl[d] = day_pnl.get(d, 0.0) + o[1]
            lost_today = lost_today + 1 if o[1] < 0 else 0
            peak = max(peak, x)
        today = (row.opened + pd.Timedelta(hours=7)).normalize()
        room = 1250 - (peak - x)
        if room < 500 or (day == today and lost_today >= 2) or abs(day_pnl.get(today, 0.0)) >= 50:
            continue
        risk = 0.97 * row.confidence * min(20.0, 25.0 - sum(o[2] for o in open_))
        if risk >= 3.0:
            open_.append((row.closed, row.r * risk, risk))
    return x + sum(o[1] for o in open_)


def main():
    with tempfile.TemporaryDirectory() as d, ProcessPoolExecutor(4) as ex, ThreadPoolExecutor(4) as th:
        binary = agent.compile_replay(Path(d))
        bars = dict(zip(agent.SYMBOLS, ex.map(agent.hourly, agent.SYMBOLS)))
        data = {k: agent.text(bars, k) for k in (0.0, 1.0, 2.0)}
        runs = {"learn": (1.0, 0), "proof": (1.0, 1), "no_selection": (1.0, 2), "learn_double_costs": (2.0, 0),
                "learn_no_costs": (0.0, 0), "no_selection_no_costs": (0.0, 2)}
        res = dict(zip(runs, th.map(lambda a: agent.replay(binary, data[a[0]], a[1]), runs.values())))
    res = {k: t[t.opened >= LEARNED] for k, t in res.items()}
    learn, everyone = res["learn"], res["no_selection"]
    years = [demo(learn, s) for s in pd.date_range(LEARNED, "2025-04-01", freq="MS")]
    out = {"until": str(learn.closed.max().date()),
           "runs": {k: {m: v for m, v in summary(t).items() if m not in ("cost_r", "gross_r")} for k, t in res.items()},
           "learn_by_year": learn.groupby(learn.opened.dt.year).r.agg(["size", "mean"]).to_dict("index"),
           "brains": {agent.BRAINS[k]: {"trades": int(n), "mean_r": m} for k, n, m in everyone.groupby("brain").r.agg(["size", "mean"]).itertuples()},
           "demo_year": {"starts": len(years), "p5": np.quantile(years, .05), "median": np.median(years),
                         "p95": np.quantile(years, .95), "share_positive": np.mean(np.array(years) > 0)}}
    OUT.write_text(json.dumps(out, indent=1, default=float))
    print("wrote", OUT)


if __name__ == "__main__":
    main()
