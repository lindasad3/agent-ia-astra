"""Currency strategies exactly as their papers define them, fixed before any result was seen.

Seven currencies against the dollar. A position is a share of capital; positive means long the
foreign currency. Everything is decided at a daily close and traded at the next open.

  momentum_f   Menkhoff, Sarno, Schmeling, Schrimpf 2012: buy the two strongest currencies of the
               past f months, sell the two weakest, once a month.
  trend_f      Moskowitz, Ooi, Pedersen 2012: direction of the past f months, equal risk each.
  carry        Lustig, Roussanov, Verdelhan 2011: buy the two highest interest rates, sell the two lowest.
  dollar       The same authors: long all currencies when they pay more than the dollar on average, else short.
  calm_carry   Brunnermeier, Nagel, Pedersen 2009: carry crashes when fear rises, so stand aside then.
"""
from __future__ import annotations

import io
import urllib.request

import numpy as np
import pandas as pd

from . import daily
from .data import DATA_DIR

PAIRS = {"EUR": "eurusd", "GBP": "gbpusd", "AUD": "audusd", "NZD": "nzdusd",
         "CAD": "usdcad", "CHF": "usdchf", "JPY": "usdjpy"}
BANKS = {"USD": "US", "EUR": "XM", "GBP": "GB", "AUD": "AU", "NZD": "NZ", "CAD": "CA", "CHF": "CH", "JPY": "JP"}
BIS = "https://data.bis.org/static/bulk/WS_CBPOL_csv_col.zip"
ECB = ("https://huggingface.co/datasets/ashwingopalsamy/central-bank-policy-rates/resolve/main/exports/daily.csv")
MONTH = 21
COST = 0.0003            # round trip as a share of price, as in the earlier rounds
MARKUP = 0.01            # what a retail broker keeps of the interest, per year, on every position


def prices() -> tuple[pd.DataFrame, pd.DataFrame]:
    """Open and close, all quoted as dollars per unit of foreign currency."""
    d = {k: daily.load(m) for k, m in PAIRS.items()}
    o, c = (pd.DataFrame({k: d[k][f] if PAIRS[k].endswith("usd") else 1 / d[k][f] for k in d}).sort_index() for f in "oc")
    gap = c.isna()
    c = c.ffill()
    return o.where(~gap, c), c


def rates() -> pd.DataFrame:
    """Central bank policy rates in percent, from the Bank for International Settlements. For the
    euro the BIS shows the refinancing rate; from 2009 the market followed the deposit rate."""
    f = DATA_DIR / "rates" / "policy.parquet"
    if not f.exists():
        with urllib.request.urlopen(BIS, timeout=120) as r:
            x = pd.read_csv(io.BytesIO(r.read()), compression="zip", low_memory=False)
        x = x[x.FREQ == "D"].set_index("REF_AREA").loc[list(BANKS.values())]
        x = x[[k for k in x.columns if len(k) == 10 and k[:2] in ("19", "20")]].T.astype(float)
        x.index = pd.DatetimeIndex(x.index, name="day")
        x = x.loc["2007-01-01":]
        x = x.rename(columns={v: k for k, v in BANKS.items()})
        e = pd.read_csv(ECB, parse_dates=["date"]).query("country_code == 'EA'").set_index("date").rate_pct
        e = e.loc["2009-01-01":]
        x["EUR"] = x.EUR.where(x.index < e.index[0], e.reindex(x.index, method="ffill"))
        f.parent.mkdir(parents=True, exist_ok=True)
        x.to_parquet(f)
    return pd.read_parquet(f)


def differential(r: pd.DataFrame, index: pd.DatetimeIndex) -> pd.DataFrame:
    """Yearly interest earned above the dollar. A decision counts from the day after it takes effect."""
    r = r.sort_index().ffill().shift().reindex(index, method="ffill")
    return r[list(PAIRS)].sub(r["USD"], axis=0) / 100


def month_ends(index: pd.DatetimeIndex) -> np.ndarray:
    m = index.month.to_numpy()
    return np.r_[m[1:] != m[:-1], False]


def _monthly(x: pd.DataFrame) -> pd.DataFrame:
    return x.where(pd.Series(month_ends(x.index), x.index), np.nan).ffill().fillna(0.0)


def extremes(score: pd.DataFrame, k: int = 2) -> pd.DataFrame:
    """Half a unit in each of the k best and minus half in each of the k worst."""
    full = score.notna().all(axis=1)
    rank = score.rank(axis=1, method="first")
    w = (rank > score.shape[1] - k).astype(float) - (rank <= k).astype(float)
    return (w / k).where(full, np.nan)


def positions(c: pd.DataFrame, diff: pd.DataFrame) -> dict[str, pd.DataFrame]:
    r = np.log(c).diff() + diff.shift() / 252                        # excess return of holding each currency
    total = r.cumsum()
    vol = r.ewm(span=60, min_periods=60).std() * np.sqrt(252)
    out = {}
    for f in (1, 3, 6, 12):
        out[f"momentum_{f}"] = _monthly(extremes(total - total.shift(f * MONTH)))
    for f in (1, 3, 12):
        side = np.sign(total - total.shift(f * MONTH))
        out[f"trend_{f}"] = _monthly(side * 0.10 / vol.clip(lower=0.03) / c.shape[1])
    out["carry"] = _monthly(extremes(diff))
    average = np.sign(diff.mean(axis=1))
    out["dollar"] = _monthly(pd.DataFrame({k: average / c.shape[1] for k in c}))
    out["calm_carry"] = out["carry"].where(~fear(c), 0.0)
    return out


def fear(c: pd.DataFrame) -> pd.Series:
    """Currency volatility of the past month in the top fifth of the past two years."""
    v = np.log(c).diff().abs().mean(axis=1).rolling(MONTH).mean()
    return v > v.rolling(504, min_periods=252).quantile(0.8)


def profit(w: pd.DataFrame, o: pd.DataFrame, c: pd.DataFrame, diff: pd.DataFrame,
           cost: float = COST, markup: float = MARKUP) -> pd.Series:
    """Daily return. Row t runs from the open of t to the next open."""
    held = w.shift().fillna(0.0)
    gross = held * ((o.shift(-1) / o - 1).fillna(0.0) + diff.shift().fillna(0.0) / 252)
    return (gross - held.diff().abs().fillna(0.0) * cost / 2 - held.abs() * markup / 252).sum(axis=1)


def council(parts: dict[str, pd.Series], learn: bool) -> pd.DataFrame:
    """Share of each strategy, known the evening before. Equal risk; when learning, a strategy also
    needs a good past: its Sharpe ratio so far, pulled towards 0.3 as if from ten earlier years."""
    x = pd.DataFrame(parts).shift()                  # the last row ends at tomorrow's open: not known yet
    w = 1 / (x.rolling(252, min_periods=126).std() * np.sqrt(252)).clip(lower=0.02)
    if learn:
        years = x.notna().cumsum() / 252
        s = x.expanding(126).mean() / x.expanding(126).std() * np.sqrt(252)
        w = w * ((s * years + 0.3 * 10) / (years + 10)).clip(lower=0.0)
    w = _monthly(w)
    return w.div(w.sum(axis=1).replace(0, np.nan), axis=0).fillna(0.0)


BRAINS = ("momentum_1", "trend_12", "calm_carry", "dollar")          # one per paper, its own main version


def combine(w: dict[str, pd.DataFrame], shares: pd.DataFrame) -> pd.DataFrame:
    return sum(w[k].mul(shares[k], axis=0) for k in shares)


def technical(c: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """The classic chart rules of Hsu, Taylor & Wang 2016, in both directions of the evidence:
    each follows the market; the reverse of each is added by the caller."""
    p = np.log(c)
    out = {}
    for fast in (1, 2, 5, 10, 20):
        for slow in (10, 20, 50, 100, 150, 200, 250):
            if fast < slow:
                gap = p.rolling(fast).mean() - p.rolling(slow).mean()
                for band in (0.0, 0.005, 0.01):
                    out[f"ma_{fast}_{slow}_{band}"] = np.sign(gap.where(gap.abs() > band, 0.0))
    for n in (5, 10, 20, 50, 100, 200):
        hi, lo = p.rolling(n).max().shift(), p.rolling(n).min().shift()
        for band in (0.0, 0.005):
            raw = (p > hi + band).astype(float) - (p < lo - band).astype(float)
            out[f"channel_{n}_{band}"] = raw.replace(0.0, np.nan).ffill().fillna(0.0)
            for keep in (5, 10, 20):
                out[f"channel_{n}_{band}_hold{keep}"] = raw.replace(0.0, np.nan).ffill(limit=keep - 1).fillna(0.0)
    up, down = p.diff().clip(lower=0), -p.diff().clip(upper=0)
    for n in (5, 14, 30):
        rsi = 100 * up.rolling(n).mean() / (up.rolling(n).mean() + down.rolling(n).mean())
        for edge in (10, 20):
            raw = (rsi > 50 + edge).astype(float) - (rsi < 50 - edge).astype(float)
            out[f"rsi_{n}_{edge}"] = raw
    for n in (5, 10, 21, 42, 63, 126, 189, 252):
        out[f"past_{n}"] = np.sign(p - p.shift(n))
    return {k: w.fillna(0.0) / c.shape[1] for k, w in out.items()}
