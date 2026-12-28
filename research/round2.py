"""Round 2: two questions, on prices round 1 never touched, plus the payout arithmetic.

  1. The only survivor of round 1 (USDJPY, H1 session breakout, 3 R) on 2010-2019.
  2. Do any of the 60 H1 swing variants hold up on 2016-2019?
  3. How likely is a payout from today's balance, for an assumed edge?

    python -m apex.data --symbols USDJPY --start 2010-01 --end 2019-12
    python -m apex.data --start 2016-01 --end 2019-12
    python research/round2.py
"""
from __future__ import annotations

import itertools
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from apex import data, strategies as sg                            # noqa: E402
from apex.backtest import BASE, STRESSED, Market                   # noqa: E402
from apex.firm import PROGRAMS, payout_status                      # noqa: E402
from apex.montecarlo import TYPICAL                                # noqa: E402
from apex.risk import Account, Limits, RiskKernel, load_kernel     # noqa: E402
from apex.stats import benjamini_hochberg, summary                 # noqa: E402

OUT = Path(__file__).resolve().parent / "round2.json"
INITIAL, REMAINING, MAX_DAYS, SIMS = 25_000.0, 400.0, 250, 1500


def swing(symbol):
    m1 = data.load(symbol, "2016-01", "2019-12")
    mkt, b, rows = Market(symbol, m1), sg.indicators(sg.resample(m1, 60), 60), []
    for name, target in itertools.product(sg.STRATEGIES, (1.0, 2.0, 3.0)):
        s = sg.signals(b, m1, name)
        rows.append({"symbol": symbol, "strategy": name, "target": target,
                     "bars": len(m1), **summary(mkt.run(s, target, sg.MAX_HOLD[60], bar=60))})
    return rows


def candidate():
    m1 = data.load("USDJPY", "2010-01", "2019-12")
    s = sg.signals(sg.indicators(sg.resample(m1, 60), 60), m1, "session_breakout")
    mkt, out = Market("USDJPY", m1), {}
    for label, costs in (("base", BASE), ("stressed", STRESSED)):
        t = mkt.run(s, 3.0, sg.MAX_HOLD[60], bar=60, costs=costs)
        out[label] = summary(t)
        out[label + "_by_year"] = {int(y): float(g.r.mean()) for y, g in t.groupby(t.time.dt.year)}
    return out


def flat_risk(risk):
    """Section 7 replaced by a constant risk per trade that may use the whole $400."""
    return Limits(0.0, 3 * risk, 1e9, risk, 3, ((0.0, risk),), 125.0)


def payout(case):
    """Trade until the first payout, account closure (or lockdown), or 250 trading days."""
    program_key, win, plan = case
    p = PROGRAMS[program_key]
    limits = load_kernel().limits if plan == "section 7" else flat_risk(float(plan))
    rng, ends, lengths = np.random.default_rng(0), {"payout": 0, "lost": 0, "neither": 0}, []
    buffer = p.overall_pct * INITIAL
    start = INITIAL - buffer + REMAINING          # assumes the balance never exceeded $25,000
    for _ in range(SIMS):
        k = RiskKernel(Account(INITIAL, start, start - REMAINING, p.drawdown_type, buffer,
                               p.daily_pct * INITIAL), limits)
        daily, end = [], "neither"
        for day in range(MAX_DAYS):
            if day:
                k.new_day()
            opening = k.account.balance
            for _trade in range(4):
                v = k.evaluate(TYPICAL)
                if not v.approved:
                    break
                r = 2.0 if rng.random() < win else (-3.0 if rng.random() < 0.01 else -1.0)
                k.opened("t", v.planned_risk)
                k.closed("t", v.planned_risk * r)
            daily.append(k.account.balance - opening)
            if payout_status(p, INITIAL, k.account.balance, daily).eligible:
                end = "payout"
                lengths.append(day + 1)
                break
            k.consecutive_losses = 0
            if k.account.breached or k.account.remaining <= limits.lockdown_remaining + 11:
                end = "lost"                      # one minimum trade from the end counts as ended
                break
        ends[end] += 1
    return {"program": p.name, "win": win, "plan": plan, "to_breakeven": INITIAL - start,
            **{k: v / SIMS for k, v in ends.items()},
            "median_days": float(np.median(lengths)) if lengths else None}


def main():
    with ProcessPoolExecutor(4) as ex:
        cand = ex.submit(candidate)
        rows = [r for part in ex.map(swing, list(data.POINT)) for r in part]
        cases = list(itertools.product(PROGRAMS, (1 / 3, 0.40, 0.50, 0.60), ("section 7", "25", "40", "60")))
        pay = list(ex.map(payout, cases))
        for r, k in zip(rows, benjamini_hochberg(np.array([r["p"] for r in rows]))):
            r["fdr"] = bool(k)
        OUT.write_text(json.dumps({"candidate": cand.result(), "swing": rows, "payout": pay},
                                  indent=1, default=float))
    print("wrote", OUT)


if __name__ == "__main__":
    main()
