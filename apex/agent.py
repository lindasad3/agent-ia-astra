"""Replays the live agent's own code (mt5/RiskGuard/AgentCore.mqh) over the stored prices."""
from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

import pandas as pd

from .data import load
from .risk import INSTRUMENTS

ROOT = Path(__file__).resolve().parent.parent
SYMBOLS = ("EURUSD", "GBPUSD", "USDJPY", "XAUUSD")
BRAINS = ("Breakout", "Momentum", "Pullback", "Reversion", "False break", "Squeeze", "London open", "Exhaustion")
COLUMNS = ["opened", "closed", "symbol", "brain", "mood", "direction", "r", "score", "confidence"]


def compile_replay(out: Path) -> Path:
    from tests.mt5.translate import translate
    (out / "core.inc").write_text(translate(ROOT / "mt5/RiskGuard/AgentCore.mqh"))
    binary = out / "replay"
    subprocess.run(["g++", "-std=c++17", "-O2", "-w", f"-I{out}", f"-I{ROOT / 'tests/mt5'}",
                    f"-I{ROOT / 'mt5/RiskGuard'}", str(ROOT / "tests/mt5/replay.cpp"), "-o", str(binary)], check=True)
    return binary


def hourly(symbol: str, start: str = "2016-01") -> pd.DataFrame:
    """One-hour bid bars as MT5 shows them, with New York time and the typical spread."""
    m = load(symbol, start)
    g = m.resample("60min", label="left", closed="left")
    b = pd.DataFrame({"o": g.bo.first(), "h": g.bh.max(), "l": g.bl.min(), "c": g.bc.last(),
                      "spread": (m.ac - m.bc).resample("60min", label="left", closed="left").median()}).dropna()
    local = b.index.tz_convert("America/New_York").tz_localize(None)
    b.insert(0, "ny", ((local - pd.Timestamp("1970-01-01")) // pd.Timedelta(seconds=1)).to_numpy())
    return b


def text(bars: dict[str, pd.DataFrame], stress: float = 1.0) -> str:
    parts = [str(len(bars))]
    for s, b in bars.items():
        i = INSTRUMENTS[s]
        commission = float(i.commission * stress / i.usd_per_price_unit(b.c.median()))
        parts.append(f"{len(b)} {commission!r}")
        parts.append(b.assign(spread=b.spread * stress)[["ny", "o", "h", "l", "c", "spread"]].to_csv(sep=" ", header=False, index=False))
    return "\n".join(parts)


def replay(binary: Path, data: str, mode: int) -> pd.DataFrame:
    with tempfile.TemporaryFile("w+") as f:
        f.write(data)
        f.seek(0)
        out = subprocess.run([str(binary), str(mode)], stdin=f, capture_output=True, text=True, check=True).stdout
    t = pd.DataFrame([x.split() for x in out.splitlines()], columns=COLUMNS).astype(float)
    for k in ("opened", "closed"):
        t[k] = pd.to_datetime(t[k], unit="s")                       # New York time
    t["day"] = t.opened.dt.normalize()
    t["cost_r"] = 0.0
    return t.astype({"symbol": int, "brain": int, "mood": int, "direction": int})
