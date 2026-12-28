"""The risk kernel: deterministic, model-free, and the only place a size is decided.

A strategy or model proposes (symbol, direction, stop distance). It never
proposes a size. The kernel answers with a lot size, or zero and a reason.
"""
from __future__ import annotations

import math
import tomllib
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

from .firm import PROGRAMS


@dataclass(frozen=True)
class Instrument:
    symbol: str
    contract: float            # units per lot
    commission: float          # USD per lot, round turn
    slip_market: float         # expected slippage on a market order, price units
    slip_stop: float           # expected slippage on a stop fill, price units
    quote_is_usd: bool = True
    lot_step: float = 0.01
    min_lot: float = 0.01
    max_lot: float = 50.0

    def usd_per_price_unit(self, price: float) -> float:
        """USD gained by one lot when price moves by 1.0."""
        return self.contract if self.quote_is_usd else self.contract / price

    def loss_per_lot(self, stop_distance: float, price: float) -> float:
        """Planned loss of one lot at the stop, costs included. Spread is already
        in stop_distance, which is measured from the fill to the stop."""
        return ((stop_distance + self.slip_stop) * self.usd_per_price_unit(price)
                + self.commission)


# Contract sizes and commission: fundedtradermarkets.com/instruments-specification.
# The site says "$7" without saying per side or round turn; round turn is assumed
# here and "per side" is covered by the cost stress test.
INSTRUMENTS = {
    "EURUSD": Instrument("EURUSD", 100_000, 7.0, 0.00001, 0.00002),
    "GBPUSD": Instrument("GBPUSD", 100_000, 7.0, 0.00001, 0.00002),
    "USDJPY": Instrument("USDJPY", 100_000, 7.0, 0.001, 0.002, quote_is_usd=False),
    "XAUUSD": Instrument("XAUUSD", 100, 7.0, 0.03, 0.06),
}


@dataclass(frozen=True)
class Limits:
    lockdown_remaining: float
    max_daily_loss: float
    max_three_day_loss: float
    max_open_risk: float
    max_consecutive_losses: int
    tiers: tuple[tuple[float, float], ...]
    stop_after_day_profit: float = math.inf

    def __post_init__(self) -> None:
        floors = [t[0] for t in self.tiers]
        risks = [t[1] for t in self.tiers]
        if floors != sorted(floors, reverse=True):
            raise ValueError("tiers must be ordered from highest remaining drawdown to lowest")
        if risks != sorted(risks, reverse=True):
            raise ValueError("risk per trade may never increase as the drawdown shrinks")
        if self.lockdown_remaining < 0:
            raise ValueError("lockdown_remaining must be >= 0")


@dataclass
class Account:
    """Mirror of the firm's own arithmetic. `floor` is the level that ends the account."""
    initial_balance: float
    balance: float
    floor: float
    drawdown_type: str
    overall_buffer: float
    daily_loss_limit: float
    equity: float = field(default=math.nan)
    day_reference: float = field(default=math.nan)

    def __post_init__(self) -> None:
        if self.drawdown_type not in ("static", "trailing", "trailing_lock"):
            raise ValueError(f"unknown drawdown_type {self.drawdown_type!r}")
        if math.isnan(self.equity):
            self.equity = self.balance
        if math.isnan(self.day_reference):
            self.day_reference = max(self.balance, self.equity)

    def book(self, pnl: float) -> None:
        """Realise a profit or loss, and ratchet a trailing floor on a new balance high."""
        self.balance += pnl
        self.equity += pnl
        if self.drawdown_type == "static":
            return
        floor = self.balance - self.overall_buffer
        if self.drawdown_type == "trailing_lock":
            floor = min(floor, self.initial_balance)
        self.floor = max(self.floor, floor)

    @property
    def daily_floor(self) -> float:
        return self.day_reference - self.daily_loss_limit

    @property
    def remaining(self) -> float:
        """Dollars left before the firm closes the account, on the worse of balance and equity."""
        return min(self.balance, self.equity) - max(self.floor, self.daily_floor)

    @property
    def breached(self) -> bool:
        return self.remaining <= 0


@dataclass(frozen=True)
class Proposal:
    symbol: str
    direction: int             # +1 buy, -1 sell
    price: float
    stop_distance: float       # price units, fill to stop, always positive


@dataclass(frozen=True)
class Verdict:
    lots: float
    planned_risk: float
    reason: str

    @property
    def approved(self) -> bool:
        return self.lots > 0


class RiskKernel:
    def __init__(self, account: Account, limits: Limits,
                 instruments: dict[str, Instrument] | None = None):
        self.account = account
        self.limits = limits
        self.instruments = instruments or INSTRUMENTS
        self.open_risk: dict[str, float] = {}      # ticket -> planned loss in USD
        self.consecutive_losses = 0
        self.halted: str | None = None             # infrastructure halt; cleared by a human
        self._day_start = account.balance
        self._day_balance = account.balance
        self._day_starts: deque[float] = deque([account.balance], maxlen=3)

    # --- clock ---------------------------------------------------------------
    def new_day(self) -> None:
        """Call at the firm's daily reset (17:00 New York)."""
        a = self.account
        a.day_reference = max(a.balance, a.equity)
        self._day_start = max(a.balance, a.equity)
        self._day_balance = a.balance
        self._day_starts.append(self._day_start)
        self.consecutive_losses = 0

    # --- budget --------------------------------------------------------------
    def tier_risk(self) -> float:
        for floor, risk in self.limits.tiers:
            if self.account.remaining > floor:
                return risk
        return 0.0

    def budget(self) -> tuple[float, str]:
        """Largest planned loss allowed right now, and which limit is binding."""
        a, lim = self.account, self.limits
        if self.halted:
            return 0.0, f"halted: {self.halted}"
        if a.breached:
            return 0.0, "account breached"
        if a.remaining <= lim.lockdown_remaining:
            return 0.0, "lockdown"
        if self.consecutive_losses >= lim.max_consecutive_losses:
            return 0.0, "consecutive losses: waiting for next day"
        if a.balance - self._day_balance >= lim.stop_after_day_profit:
            return 0.0, "daily profit reached"
        worst = min(a.balance, a.equity)
        used = sum(self.open_risk.values())
        # If every open stop is hit, all of these must still hold.
        options = {
            "tier": self.tier_risk(),
            "combined open risk": lim.max_open_risk - used,
            "distance to lockdown": a.remaining - lim.lockdown_remaining - used,
            "daily loss": lim.max_daily_loss - (self._day_start - worst) - used,
            "three-day loss": lim.max_three_day_loss - (max(self._day_starts) - worst) - used,
        }
        name = min(options, key=options.__getitem__)
        return max(0.0, options[name]), name

    # --- decisions -----------------------------------------------------------
    def evaluate(self, p: Proposal) -> Verdict:
        inst = self.instruments.get(p.symbol)
        if inst is None:
            return Verdict(0.0, 0.0, f"unknown instrument {p.symbol}")
        if p.direction not in (1, -1):
            return Verdict(0.0, 0.0, "direction must be +1 or -1")
        if not (math.isfinite(p.stop_distance) and p.stop_distance > 0
                and math.isfinite(p.price) and p.price > 0):
            return Verdict(0.0, 0.0, "a trade needs a finite, positive price and stop distance")
        budget, name = self.budget()
        if budget <= 0:
            return Verdict(0.0, 0.0, name)
        per_lot = inst.loss_per_lot(p.stop_distance, p.price)
        # The epsilon absorbs float noise in 0.15/0.01; flooring never rounds risk up.
        steps = math.floor(budget / per_lot / inst.lot_step + 1e-9)
        lots = round(min(steps * inst.lot_step, inst.max_lot), 8)
        if lots < inst.min_lot:
            return Verdict(0.0, 0.0, f"minimum lot would exceed the budget ({name})")
        return Verdict(lots, lots * per_lot, name)

    def opened(self, ticket: str, planned_risk: float) -> None:
        if ticket in self.open_risk:
            raise ValueError(f"duplicate ticket {ticket}")
        self.open_risk[ticket] = planned_risk

    def stop_moved(self, ticket: str, planned_risk: float) -> None:
        """Risk on an open trade may only go down. Widening a stop is refused."""
        if planned_risk > self.open_risk[ticket] + 1e-9:
            raise ValueError("widening a stop is not allowed")
        self.open_risk[ticket] = max(0.0, planned_risk)

    def closed(self, ticket: str, pnl: float) -> None:
        """Book a full close. `pnl` is net of commission."""
        self.open_risk.pop(ticket)
        self.account.book(pnl)
        self.consecutive_losses = self.consecutive_losses + 1 if pnl < 0 else 0

    def mark(self, floating_pnl: float) -> None:
        self.account.equity = self.account.balance + floating_pnl

    def halt(self, reason: str) -> None:
        self.halted = reason


def load_kernel(path: str | Path = "config/account.toml") -> RiskKernel:
    cfg = tomllib.loads(Path(path).read_text())
    a, lim = cfg["account"], cfg["limits"]
    program = PROGRAMS[a["program"]]
    initial = a["initial_balance"]
    account = Account(
        initial_balance=initial, balance=a["balance"],
        floor=a["balance"] - a["remaining_drawdown"], drawdown_type=program.drawdown_type,
        overall_buffer=program.overall_pct * initial,
        daily_loss_limit=program.daily_pct * initial)
    limits = Limits(**{**lim, "tiers": tuple(tuple(t) for t in lim["tiers"])})
    return RiskKernel(account, limits)
