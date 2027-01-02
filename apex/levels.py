"""Round numbers (Osler 2001) and the cheapest hour to trade (BIS 2020), on one-minute bid and ask.

Osler found take-profit orders exactly at round numbers, which should turn prices around there, and
stop-loss orders just behind them, which should speed prices up once they are crossed. The same
events at levels that are not round show what would have happened anyway.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from numba import njit

ROUND, PLAIN = (0, 50), (15, 35, 65, 85)        # last two digits in pips
HOLD = (15, 60)                                 # minutes
BEYOND = 5                                      # pips behind the level where the stops are
QUIET = 60                                      # minutes without a visit, so that each event is new


@njit(cache=True)
def visits(price, minute, level_step, offset, quiet):
    """(bar, direction) whenever the price reaches a level it has not been at for `quiet` minutes."""
    n = len(price)
    bars, side, k = np.empty(n, np.int64), np.empty(n, np.int64), 0
    last = {np.int64(0): np.int64(-10**9)}
    for t in range(1, n):
        a, b = price[t - 1], price[t]
        if a == b or minute[t] - minute[t - 1] > 5:
            continue
        lo, hi = min(a, b), max(a, b)
        first = int(np.ceil((lo - offset) / level_step))
        q = first
        while q * level_step + offset <= hi:
            if q * level_step + offset != a:
                if minute[t] - last.get(q, -10**9) > quiet:
                    bars[k], side[k] = t, 1 if b > a else -1
                    k += 1
                last[q] = minute[t]
            q += 1
    return bars[:k], side[:k]


def after(d: pd.DataFrame, pip: float, offset: float, hold: int, behind: float = 0.0) -> pd.DataFrame:
    """Follow the market once a level (plus `behind` pips) is reached. `gross` is on mid prices, `net`
    buys at the ask and sells at the bid. Entry at the next bar's open. In pips."""
    mid = ((d.bc + d.ac) / 2 / pip).to_numpy()
    minute = d.index.as_unit("s").asi8 // 60
    rows = []
    for way in ((1, -1) if behind else (0,)):
        b, s = visits(mid, minute, 100.0, float(offset) + way * behind, QUIET)
        keep = np.ones(len(b), bool) if way == 0 else s == way
        rows.append(pd.DataFrame({"bar": b[keep], "side": s[keep]}))
    e = pd.concat(rows).sort_values("bar")
    i = e.bar.to_numpy() + 1
    j = np.searchsorted(minute, minute[np.minimum(i, len(d) - 1)] + hold)
    ok = (j < len(d)) & (i < len(d))
    i, j, side = i[ok], j[ok], e.side.to_numpy()[ok]
    ok = minute[j] - minute[i] < hold + 10
    i, j, side = i[ok], j[ok], side[ok]
    bo, ao = d.bo.to_numpy() / pip, d.ao.to_numpy() / pip
    gross = side * ((bo[j] + ao[j]) - (bo[i] + ao[i])) / 2
    half = (ao[i] - bo[i] + ao[j] - bo[j]) / 2
    return pd.DataFrame({"day": d.index[i].normalize(), "gross": gross, "spread": half})


def spread_by_hour(d: pd.DataFrame, pip: float) -> pd.Series:
    """Average spread in pips by New York hour."""
    ny = d.index.tz_convert("America/New_York").hour
    return ((d.ac - d.bc) / pip).groupby(np.asarray(ny)).mean()
