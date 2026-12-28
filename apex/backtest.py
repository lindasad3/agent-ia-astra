"""Glue: signals + engine -> a table of trades in R (multiples of planned risk)."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .engine import POLICIES, simulate
from .risk import INSTRUMENTS
from .strategies import FLAT_MINUTE


@dataclass(frozen=True)
class Costs:
    spread: float = 1.0
    slippage: float = 1.0
    commission: float = 1.0


BASE = Costs()
STRESSED = Costs(spread=1.5, slippage=2.0, commission=2.0)   # commission x2 = "$7 per side"


class Market:
    """M1 arrays of one symbol, ready for the engine."""

    def __init__(self, symbol: str, m1: pd.DataFrame):
        self.symbol, self.m1, self.inst = symbol, m1, INSTRUMENTS[symbol]
        self.arrays = tuple(m1[c].to_numpy(np.float64)
                            for c in ("bo", "bh", "bl", "bc", "ao", "ah", "al", "ac"))
        self.minute = (m1.index.as_unit("ns").asi8 // 60_000_000_000).astype(np.int64)

    def run(self, sig: pd.DataFrame, target_r: float, max_hold: int, policy: str = "fixed",
            costs: Costs = BASE, direction: np.ndarray | None = None,
            one_at_a_time: bool = True, bar: int = 5) -> pd.DataFrame:
        entry = sig["entry"].to_numpy(np.int64)
        d = (sig["direction"].to_numpy() if direction is None else direction).astype(np.int64)
        stop = sig["stop"].to_numpy(np.float64)
        day = self.minute[entry] // 1440
        if bar >= 60:                                  # swing trades close on Friday
            day = day + (4 - sig.index.day_of_week.to_numpy())
        flat_at = day * 1440 + FLAT_MINUTE
        r = simulate(*self.arrays, self.minute, entry, d, stop, float(target_r), int(max_hold),
                     flat_at, POLICIES[policy], self.inst.slip_market * costs.slippage,
                     self.inst.slip_stop * costs.slippage, costs.spread, one_at_a_time, int(bar))
        price = self.arrays[0][entry]
        usd = self.inst.contract if self.inst.quote_is_usd else self.inst.contract / price
        commission = self.inst.commission * costs.commission / usd
        # R is defined on the full planned loss, exactly as the risk kernel sizes it.
        risk = stop + self.inst.slip_stop + self.inst.commission / usd
        t = pd.DataFrame({
            "time": sig.index, "direction": d, "stop": stop, "risk": risk,
            "r": (r[:, 2] - commission) / risk,
            "cost_r": (r[:, 3] + r[:, 4] + commission) / risk,
            "usd_per_unit": usd,
            "minutes": self.minute[r[:, 1].astype(int)] - self.minute[entry],
            "mae_r": r[:, 5] / risk, "mfe_r": r[:, 6] / risk,
        }, index=np.arange(len(sig)))
        t["day"] = t["time"].dt.normalize()
        return t[r[:, 0] == 1]
