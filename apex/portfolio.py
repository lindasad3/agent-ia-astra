"""Many weak signals on many markets, combined the way a systematic fund does it.

Every signal and its sign is fixed in advance from the published literature. Nothing is
picked by looking at results. A signal computed at a close is traded at the next open.
Positions are in risk units: 1.0 means one day of average volatility moves it by 1 unit.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from numba import njit

FAMILIES = {
    "trend": ("mom_21", "mom_63", "mom_126", "mom_252", "ewmac_8", "ewmac_16", "ewmac_32",
              "range_20", "range_55", "range_120", "accel_63", "relative_126"),
    "reversal": ("rev_1", "rev_5", "relative_rev_5"),
    "value": ("value_5y",),
    "skew": ("skew_1y",),
    "season": ("same_month", "same_weekday"),
    "premium": ("long_indices",),
}
SIGNALS = tuple(s for f in FAMILIES.values() for s in f)
INDICES = ("grxeur", "jpxjpy", "ukxgbp", "nsxusd", "spxusd")
VOL_SPAN, BUFFER = 40, 0.25
VOL_FLOOR = 0.002        # 0.2% a day: a pegged currency must not get a gigantic position
STALE = 5                # sessions without a new price before a market is dropped


def scaled(x: pd.DataFrame) -> pd.DataFrame:
    """Average size 1, using only the past two years, and never above 2."""
    return (x / x.abs().rolling(500, min_periods=100).mean()).clip(-2, 2)


def volatility(c: pd.DataFrame) -> pd.DataFrame:
    """Daily volatility. An unchanged close means missing data, not a calm market."""
    r = np.log(c).diff()
    return r.where(r != 0).ewm(span=VOL_SPAN, min_periods=VOL_SPAN).std().clip(lower=VOL_FLOOR)


def stale(c: pd.DataFrame) -> pd.DataFrame:
    return (c.diff() != 0).rolling(STALE).sum() == 0


def signals(c: pd.DataFrame, h: pd.DataFrame, l: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """All known at the close of each row. Positive means buy."""
    p, vol = np.log(c), volatility(c)
    r = p.diff()
    out = {}
    for n in (21, 63, 126, 252):
        out[f"mom_{n}"] = scaled((p - p.shift(n)) / vol)
    for n in (8, 16, 32):
        out[f"ewmac_{n}"] = scaled((p.ewm(span=n).mean() - p.ewm(span=4 * n).mean()) / vol)
    for n in (20, 55, 120):
        hi, lo = h.rolling(n).max(), l.rolling(n).min()
        out[f"range_{n}"] = scaled((c - (hi + lo) / 2) / (hi - lo))
    out["accel_63"] = scaled((p - 2 * p.shift(63) + p.shift(126)) / vol)
    rel = (p - p.shift(126)) / vol
    out["relative_126"] = scaled(rel.sub(rel.mean(axis=1), axis=0))
    out["rev_1"] = scaled(-r / vol)
    out["rev_5"] = scaled(-(p - p.shift(5)) / vol)
    rel = (p - p.shift(5)) / vol
    out["relative_rev_5"] = scaled(-rel.sub(rel.mean(axis=1), axis=0))
    out["value_5y"] = scaled(-(p - p.shift(1250).rolling(250, min_periods=100).mean()) / vol)
    out["skew_1y"] = scaled(-r.rolling(252, min_periods=200).skew())
    z = r / vol.shift()
    # The next session decides which month or weekday applies; the calendar is known in advance.
    nxt = pd.DatetimeIndex(c.index + pd.offsets.BDay(1))
    out["same_month"] = scaled(_calendar_mean(z, z.index.month, nxt.month, 60))
    out["same_weekday"] = scaled(_calendar_mean(z, z.index.day_of_week, nxt.day_of_week, 50))
    out["long_indices"] = pd.DataFrame(
        np.where(vol.notna() & np.isin(c.columns, INDICES), 1.0, 0.0), c.index, c.columns)
    return {k: out[k].fillna(0.0) for k in SIGNALS}


def _calendar_mean(z: pd.DataFrame, today: np.ndarray, tomorrow: np.ndarray, least: int) -> pd.DataFrame:
    """Average of all past sessions in the same calendar slot as the next session."""
    out = pd.DataFrame(np.nan, z.index, z.columns)
    for slot in np.unique(today):
        past = z.mul(np.where(today == slot, 1.0, np.nan), axis=0).expanding(min_periods=least).mean()
        at = np.asarray(tomorrow == slot)
        out[at] = past[at]
    return out


def combined(sig: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Equal weight inside a family, then equal weight across families."""
    fam = [sum(sig[s] for s in names) / len(names) for names in FAMILIES.values()]
    return scaled(sum(fam) / len(fam)).fillna(0.0)


@njit(cache=True)
def hold(target, buffer):
    """Trade only when the target is further than `buffer` from what is held, and then
    only to the edge. Saves most of the costs of tiny adjustments."""
    held = np.zeros_like(target)
    for j in range(target.shape[1]):
        x = 0.0
        for t in range(target.shape[0]):
            w = target[t, j]
            if w > x + buffer:
                x = w - buffer
            elif w < x - buffer:
                x = w + buffer
            if w == 0.0:
                x = 0.0
            held[t, j] = x
    return held


def pnl(target: pd.DataFrame, o: pd.DataFrame, c: pd.DataFrame, cost: pd.Series,
        financing: float = 0.0) -> pd.DataFrame:
    """Daily profit per market in risk units. Row t is earned from the open of t to the next open.
    `cost` is the round trip as a share of price; `financing` a yearly charge on every position."""
    vol = volatility(c).shift()                              # known at yesterday's close
    target = target.where(~stale(c), 0.0)
    pos = pd.DataFrame(hold(target.to_numpy(float), BUFFER), target.index, target.columns).shift().fillna(0.0)
    size = (pos / vol).replace([np.inf, -np.inf], 0.0).fillna(0.0)      # notional
    gross = size * (o.shift(-1) / o - 1).fillna(0.0)
    paid = size.diff().abs().fillna(0.0) * cost / 2
    return gross - paid - size.abs() * financing / 252


def report(daily: pd.Series) -> dict:
    """Statistics on months, which hardly overlap."""
    m = daily.resample("MS").sum()
    t = m.mean() / m.std() * np.sqrt(len(m)) if m.std() > 0 else 0.0
    curve = daily.cumsum()
    yearly = daily.std() * np.sqrt(252)
    return {"months": len(m), "sharpe": m.mean() / m.std() * np.sqrt(12) if m.std() > 0 else 0.0, "t": t,
            "worst_fall_in_years_of_vol": (curve.cummax() - curve).max() / yearly if yearly > 0 else 0.0}


@njit(cache=True)
def payout_race(z, steps, mean, vol, stop_at, room, buffer, need, day_min, best_share, days_needed, daily_limit):
    """One row of `z` per simulated account, `steps` columns per trading day. `mean` and `vol`
    are dollars per step. Trading stops for the day at a profit of `stop_at`, because one big
    day breaks the consistency rule. The account closes `room` below the start; that floor only
    rises once it is less than `buffer` below the balance. Counts (paid out, closed, neither) and days until payout."""
    paid = lost = waited = 0
    for i in range(z.shape[0]):
        x, floor, best, good, done = 0.0, -room, 0.0, 0, False
        for t in range(z.shape[1] // steps):
            d = 0.0
            for s in range(steps):
                d += mean + vol * z[i, t * steps + s]
                if d <= -daily_limit or x + d <= floor:
                    done = True
                    break
                if d >= stop_at:
                    d = stop_at
                    break
            if done:
                lost += 1
                break
            x += d
            floor = max(floor, x - buffer)
            best = max(best, d)
            good += d >= day_min
            profit = x - need[0]                             # above the starting balance
            if good >= days_needed and profit >= need[1] and best <= best_share * profit:
                paid += 1
                waited += t + 1
                done = True
                break
    return paid, lost, z.shape[0] - paid - lost, waited
