"""Dukascopy ticks -> one-minute bars that keep bid and ask separate.

Bid and ask are kept apart because the spread is the largest single cost of
short-horizon trading: a backtest on mid prices would hide it.

    python -m apex.data --symbols EURUSD XAUUSD --start 2020-01 --end 2026-04
"""
from __future__ import annotations

import argparse
import io
import os
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

REPO = "https://huggingface.co/datasets/Henrik404/dukascopy-ticks/resolve/main"
# Second mirror of the same feed; fills USDJPY after 2022-10, absent from the first.
FALLBACK = "https://huggingface.co/datasets/expected-value/dukascopy-ticks/resolve/main"
POINT = {"EURUSD": 100_000, "GBPUSD": 100_000, "USDJPY": 1_000, "XAUUSD": 1_000}
DATA_DIR = Path(os.environ.get("APEX_DATA", Path(__file__).resolve().parent.parent / "data"))
COLUMNS = ["bo", "bh", "bl", "bc", "ao", "ah", "al", "ac", "n"]


def ticks_to_m1(ticks: pd.DataFrame, point: int) -> pd.DataFrame:
    """Aggregate raw ticks to M1. Index = bar OPEN time (UTC). Empty minutes are absent."""
    ms = ticks["timestamp"].dt.as_unit("ms").astype("int64").to_numpy()
    bid = ticks["bid"].to_numpy(dtype=np.float64) / point
    ask = ticks["ask"].to_numpy(dtype=np.float64) / point
    if (np.diff(ms) < 0).any():
        order = np.argsort(ms, kind="stable")
        ms, bid, ask = ms[order], bid[order], ask[order]
    ok = (bid > 0) & (ask >= bid)
    minute, bid, ask = ms[ok] // 60_000, bid[ok], ask[ok]
    first = np.flatnonzero(np.r_[True, minute[1:] != minute[:-1]])
    last = np.r_[first[1:], len(minute)] - 1
    cols = [f(x) for x in (bid, ask) for f in (
        lambda x: x[first], lambda x: np.maximum.reduceat(x, first),
        lambda x: np.minimum.reduceat(x, first), lambda x: x[last])]
    index = pd.DatetimeIndex(minute[first] * 60_000_000_000, tz="UTC", name="time")
    return pd.DataFrame(dict(zip(COLUMNS, [*cols, last - first + 1])), index=index)


def _fetch(url: str, attempts: int = 5) -> bytes:
    for i in range(attempts):
        try:
            with urllib.request.urlopen(url, timeout=120) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                raise
            err: Exception = e
        except Exception as e:  # network errors: retry with backoff
            err = e
        time.sleep(2 ** (i + 1))
    raise RuntimeError(f"failed after {attempts} attempts: {url}") from err


def fetch_ticks(symbol: str, month: str) -> pd.DataFrame:
    raw = _fetch(f"{REPO}/data/{symbol}/{symbol}_{month}.parquet")
    return pd.read_parquet(io.BytesIO(raw), columns=["timestamp", "bid", "ask"])


def fetch_ticks_fallback(symbol: str, month: str) -> pd.DataFrame:
    pair = f"{symbol[:3]}_{symbol[3:]}".lower()
    raw = _fetch(f"{FALLBACK}/{pair}/{month.replace('-', '_')}.parquet")
    df = pd.read_parquet(io.BytesIO(raw), columns=["bid", "ask"])
    index = df.index.tz_localize("UTC") if df.index.tz is None else df.index
    return df.reset_index(drop=True).assign(timestamp=index)


def build_month(symbol: str, month: str, out_dir: Path) -> str:
    dst = out_dir / symbol / f"{month}.parquet"
    if dst.exists():
        return f"{symbol} {month} cached"
    try:
        ticks, point = fetch_ticks(symbol, month), POINT[symbol]
    except urllib.error.HTTPError:
        try:
            ticks, point = fetch_ticks_fallback(symbol, month), 1
        except urllib.error.HTTPError:
            return f"{symbol} {month} MISSING"
    bars = ticks_to_m1(ticks, point)
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_suffix(".tmp")
    bars.to_parquet(tmp)
    tmp.rename(dst)
    return f"{symbol} {month} {len(bars)} bars from {len(ticks)} ticks"


def load(symbol: str, start: str | None = None, end: str | None = None,
         data_dir: Path = DATA_DIR) -> pd.DataFrame:
    files = sorted((data_dir / "m1" / symbol).glob("*.parquet"))
    files = [f for f in files if (start is None or f.stem >= start[:7])
             and (end is None or f.stem <= end[:7])]
    if not files:
        raise FileNotFoundError(f"no bars for {symbol}; run: python -m apex.data --symbols {symbol}")
    df = pd.concat([pd.read_parquet(f) for f in files])
    df = df[~df.index.duplicated()].sort_index()
    df.index = df.index.as_unit("ns")
    return df


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--symbols", nargs="+", default=list(POINT))
    p.add_argument("--start", default="2020-01")
    p.add_argument("--end", default="2026-04")
    p.add_argument("--workers", type=int, default=6)
    a = p.parse_args()
    months = [str(m) for m in pd.period_range(a.start, a.end, freq="M")]
    jobs = [(s, m) for s in a.symbols for m in months]
    with ThreadPoolExecutor(a.workers) as ex:
        for msg in ex.map(lambda j: build_month(j[0], j[1], DATA_DIR / "m1"), jobs):
            print(msg, flush=True)


if __name__ == "__main__":
    main()
