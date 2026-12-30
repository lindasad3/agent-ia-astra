"""Daily bars (17:00 New York close) for the firm's markets, and a daily trend engine.

    python -m apex.daily          # about 2.4 GB downloaded, about 10 MB kept
"""
from __future__ import annotations

import os
import shutil
import tempfile
import urllib.request
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
from numba import njit

from .data import DATA_DIR

REPO = "https://huggingface.co/datasets/elthariel/histdata_fx_1m/resolve/main"
FX = ("audcad audjpy audnzd audusd cadchf cadjpy chfjpy euraud eurcad eurchf eurgbp eurjpy eurnzd "
      "eurusd gbpaud gbpcad gbpchf gbpjpy gbpnzd gbpusd nzdcad nzdchf nzdjpy nzdusd usdcad usdchf "
      "usdjpy").split()
# file -> (firm's symbol, units per lot, quote currency, round-trip cost as a share of price).
# Units per lot come from the firm's specification page; costs are deliberately cautious.
OTHER = {
    "xauusd": ("XAUUSD", 100, "usd", 0.0004), "xagusd": ("XAGUSD", 5_000, "usd", 0.0015),
    "bcousd": ("BRENT", 1_000, "usd", 0.0010), "wtiusd": ("WTI", 1_000, "usd", 0.0010),
    "grxeur": ("GER40", 25, "eur", 0.0003), "jpxjpy": ("JAP225", 10, "jpy", 0.0005),
    "ukxgbp": ("UK100", None, "gbp", 0.0004), "nsxusd": ("US100", 20, "usd", 0.0003),
    "spxusd": ("US500", 50, "usd", 0.0003),
}
MARKETS = {**{p: (p.upper(), 100_000, p[3:], 0.0003) for p in FX}, **OTHER}


def m1_to_daily(m1: pd.DataFrame) -> pd.DataFrame:
    """Trading day = 17:00 to 17:00 New York, labelled by the date it closes."""
    local = pd.DatetimeIndex(m1["ts"]).tz_convert("America/New_York").tz_localize(None)
    day = (local + pd.Timedelta(hours=7)).normalize()
    g = m1.groupby(np.asarray(day), sort=True)
    d = pd.DataFrame({"o": g["open"].first(), "h": g["high"].max(), "l": g["low"].min(),
                      "c": g["close"].last(), "n": g.size()})
    d.index = pd.DatetimeIndex(d.index, name="day")
    return d[(d.n >= 120) & (d.index.day_of_week < 5)]


def build(market: str) -> str:
    dst = DATA_DIR / "daily" / f"{market}.parquet"
    if dst.exists():
        return f"{market} cached"
    dst.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(suffix=".parquet")
    os.close(fd)
    try:
        with urllib.request.urlopen(f"{REPO}/{market}/ticks.parquet", timeout=120) as r, open(tmp, "wb") as f:
            shutil.copyfileobj(r, f)
        d = m1_to_daily(pd.read_parquet(tmp, columns=["ts", "open", "high", "low", "close"]))
        d.to_parquet(dst)
    finally:
        os.unlink(tmp)
    return f"{market} {len(d)} days {d.index[0].date()} to {d.index[-1].date()}"


# The DAX file holds the Euro Stoxx 50 between these dates, at about a quarter of the price.
SEAMS = {"grxeur": ("2020-06-15", "2023-12-04")}


def join_seams(d: pd.DataFrame, seams: tuple[str, ...]) -> pd.DataFrame:
    """Scale everything before a seam so that prices join up there. Percentage moves are kept."""
    d = d.copy()
    for day in seams:
        i = d.index.get_loc(pd.Timestamp(day))
        d.loc[: d.index[i - 1], ["o", "h", "l", "c"]] *= d.o.iloc[i] / d.c.iloc[i - 1]
    return d


def load(market: str) -> pd.DataFrame:
    """From 2008: earlier files contain absurd prices (EURUSD in 2001, GBPCHF in 2007...).
    AUDCAD also has a hole and a false jump in June 2008."""
    d = pd.read_parquet(Path(DATA_DIR) / "daily" / f"{market}.parquet")
    d = d[d.index >= ("2008-07-01" if market == "audcad" else "2008-01-01")]
    return join_seams(d, SEAMS.get(market, ()))


def wanted_position(d: pd.DataFrame, rule: str) -> tuple[np.ndarray, np.ndarray]:
    """(entry direction, exit code) known at each close. Exit code: 1 closes longs, -1 closes shorts."""
    if rule.startswith("donchian"):
        n_in, n_out = map(int, rule.split("_")[1:])
        hi, lo = d.h.rolling(n_in).max().shift(), d.l.rolling(n_in).min().shift()
        xh, xl = d.h.rolling(n_out).max().shift(), d.l.rolling(n_out).min().shift()
        return (np.where(d.c > hi, 1, np.where(d.c < lo, -1, 0)),
                np.where(d.c < xl, 1, np.where(d.c > xh, -1, 0)))
    look = int(rule.split("_")[1])                       # momentum: sign of the past return
    s = np.nan_to_num(np.sign(d.c - d.c.shift(look))).astype(int)
    return s, -s


@njit(cache=True)
def trend_trades(o, h, l, c, atr, enter, leave, cost, stop_atr):
    """Decide at the close, act at the next open, hard stop at stop_atr ATRs.
    Returns trades (entry, exit, direction, R, risk) and the daily mark-to-market in R."""
    n = len(c)
    trades, daily = np.zeros((n, 5)), np.zeros(n)
    k, pos, fill, stop, risk, i0, mark = 0, 0, 0.0, 0.0, 1.0, 0, 0.0
    for t in range(1, n):
        if pos != 0:
            out, px = False, 0.0
            if leave[t - 1] == pos:
                out, px = True, o[t]
            elif pos * (l[t] if pos > 0 else h[t]) <= pos * stop:
                out, px = True, pos * min(pos * stop, pos * o[t])
            if out:
                daily[t] += pos * (px - mark) / risk
                trades[k] = np.array([i0, t, pos, pos * (px - fill) / risk - cost * fill / risk, risk])
                k += 1
                pos = 0
            else:
                daily[t] += pos * (c[t] - mark) / risk
                mark = c[t]
        if pos == 0 and enter[t - 1] != 0 and atr[t - 1] > 0 and not (k and trades[k-1, 1] == t and trades[k-1, 2] == enter[t-1]):
            pos, fill, i0 = enter[t - 1], o[t], t
            risk = stop_atr * atr[t - 1]
            stop = fill - pos * risk
            daily[t] -= cost * fill / risk
            if pos * (l[t] if pos > 0 else h[t]) <= pos * stop:
                daily[t] -= 1.0
                trades[k] = np.array([i0, t, pos, -1.0 - cost * fill / risk, risk])
                k += 1
                pos = 0
            else:
                daily[t] += pos * (c[t] - fill) / risk
                mark = c[t]
    return trades[:k], daily


def run(d: pd.DataFrame, rule: str, cost: float, stop_atr: float = 2.0,
        enter: np.ndarray | None = None) -> tuple[pd.DataFrame, pd.Series]:
    pc = d.c.shift()
    tr = pd.concat([d.h - d.l, (d.h - pc).abs(), (d.l - pc).abs()], axis=1).max(axis=1)
    atr = tr.rolling(20).mean().fillna(0.0).to_numpy()
    e, x = wanted_position(d, rule)
    e = e if enter is None else enter
    t, daily = trend_trades(*(d[k].to_numpy(float) for k in "ohlc"), atr, e.astype(np.int64),
                            x.astype(np.int64), float(cost), float(stop_atr))
    t = pd.DataFrame(t, columns=["entry", "exit", "direction", "r", "risk"])
    t["days"] = t.exit - t.entry
    t["day"] = d.index[t.entry.astype(int)]
    t["closed"] = d.index[t.exit.astype(int)]
    return t, pd.Series(daily, d.index)


def main() -> None:
    with ProcessPoolExecutor(3) as ex:                   # each file needs about 1.5 GB to parse
        for msg in ex.map(build, MARKETS):
            print(msg, flush=True)


if __name__ == "__main__":
    main()
