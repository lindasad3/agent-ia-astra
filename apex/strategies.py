"""Section 2 hypotheses as plain rules with textbook parameters.

Each returns, per completed bar, a direction (+1/-1/0) and a stop distance.
Everything at row t uses bars up to and including t; the trade opens on the next
minute. Parameters are conventional defaults and were not tuned.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

MAX_HOLD = {5: 30, 15: 240, 60: 2880}  # minutes, by signal timeframe: scalp, intraday, swing
ENTRY_HOURS = (7, 20)                # UTC, London open to late New York
FLAT_MINUTE = 20 * 60 + 45           # flat before the 17:00 New York reset (swing: Friday only)


def resample(m1: pd.DataFrame, tf: int) -> pd.DataFrame:
    """Mid-price bars indexed by CLOSE time."""
    mid = pd.DataFrame({k: 0.5 * (m1["b" + k] + m1["a" + k]) for k in "ohlc"})
    b = mid.resample(f"{tf}min", label="right", closed="left").agg(
        {"o": "first", "h": "max", "l": "min", "c": "last"}).dropna()
    b["spread"] = (m1["ac"] - m1["bc"]).resample(f"{tf}min", label="right", closed="left").median()
    return b


def indicators(b: pd.DataFrame, tf: int) -> pd.DataFrame:
    b = b.copy()
    pc = b["c"].shift()
    tr = pd.concat([b.h - b.l, (b.h - pc).abs(), (b.l - pc).abs()], axis=1).max(axis=1)
    b["atr"] = tr.rolling(14).mean()
    b["atr_slow"] = tr.rolling(96).mean()
    b["hh"], b["ll"] = b.h.rolling(20).max().shift(), b.l.rolling(20).min().shift()
    ma, sd = b.c.rolling(20).mean(), b.c.rolling(20).std()
    b["z"] = (b.c - ma) / sd
    b["width"] = sd / b["atr_slow"]
    b["width_rank"] = b["width"].shift().rolling(96).rank(pct=True)
    b["mom"] = (b.c - b.c.shift(3)) / b.atr
    b["eff"] = (b.c - b.c.shift(20)).abs() / b.c.diff().abs().rolling(20).sum()
    span = 50 * 60 // tf                                   # 50-hour EMA: H1 context
    b["trend"] = (b.c - b.c.ewm(span=span, min_periods=span).mean()) / b.atr_slow
    asia = b[(b.index.hour < 7) & (b.index.hour + b.index.minute > 0)]
    by_day = asia.groupby(asia.index.normalize())
    day = b.index.normalize()
    b["asia_h"] = by_day.h.max().reindex(day).to_numpy()
    b["asia_l"] = by_day.l.min().reindex(day).to_numpy()
    return b


def momentum(b):
    d = np.where((b.mom > 1.5) & (b.trend > 0), 1, np.where((b.mom < -1.5) & (b.trend < 0), -1, 0))
    return d, 1.5 * b.atr


def failed_breakout(b):
    """Liquidity sweep: pierce the 20-bar extreme, close back inside; stop beyond the wick."""
    up, dn = (b.h > b.hh) & (b.c < b.hh), (b.l < b.ll) & (b.c > b.ll)
    d = np.where(up & ~dn, -1, np.where(dn & ~up, 1, 0))
    wick = np.where(d < 0, b.h - b.c, b.c - b.l) + 0.25 * b.atr
    return d, pd.Series(wick, b.index).clip(lower=0.75 * b.atr)


def volatility_expansion(b):
    quiet = b.width_rank < 0.25
    return np.where(quiet & (b.c > b.hh), 1, np.where(quiet & (b.c < b.ll), -1, 0)), 1.5 * b.atr


def mean_reversion(b):
    calm = b.eff < 0.3
    return np.where(calm & (b.z > 2), -1, np.where(calm & (b.z < -2), 1, 0)), 1.5 * b.atr


def session_breakout(b):
    """First close outside the Asian range, London morning only."""
    london = (b.index.hour >= 7) & (b.index.hour < 11)
    raw = np.where(london & (b.c > b.asia_h), 1, np.where(london & (b.c < b.asia_l), -1, 0))
    s = pd.Series(raw, b.index)
    hits = (s != 0).groupby(b.index.normalize()).cumsum()
    return np.where((s != 0) & (hits == 1), s, 0), 1.5 * b.atr


STRATEGIES = {f.__name__: f for f in
              (momentum, failed_breakout, volatility_expansion, mean_reversion, session_breakout)}
FEATURES = ["mom", "z", "eff", "trend", "width", "width_rank", "vol_ratio", "spread_atr",
            "hour", "dow", "stop_atr", "d_mom", "d_trend", "d_z"]


def signals(b: pd.DataFrame, m1: pd.DataFrame, name: str) -> pd.DataFrame:
    """Tradable signals of one strategy with their entry bar in `m1`."""
    d, stop = STRATEGIES[name](b)
    s = b.assign(direction=d, stop=np.asarray(stop, float))
    hour = s.index.hour
    s = s[(s.direction != 0) & (s.stop > 0) & (hour >= ENTRY_HOURS[0]) & (hour < ENTRY_HOURS[1])
          & (s.index.day_of_week < 5) & s.atr_slow.notna() & s.trend.notna()].copy()
    # A stop closer than three spreads is noise, not an invalidation level.
    s["stop"] = np.maximum(s.stop, 3 * s.spread)
    pos = m1.index.searchsorted(s.index)
    ok = pos < len(m1)
    s, pos = s[ok], pos[ok]
    fresh = (m1.index[pos] - s.index) <= pd.Timedelta(minutes=2)   # stale data: skip
    s, pos = s[fresh], pos[fresh]
    s["entry"] = pos
    s["vol_ratio"], s["spread_atr"] = s.atr / s.atr_slow, s.spread / s.atr
    s["hour"], s["dow"], s["stop_atr"] = s.index.hour, s.index.day_of_week, s.stop / s.atr
    for f in ("mom", "trend", "z"):
        s["d_" + f] = s.direction * s[f]
    s["strategy"] = name
    return s
