"""Funded Trader Markets "Instant" rules, as published on its FAQ (read 2026-12-28).

https://fundedtradermarkets.com/faq/category/instant-funding   (also -pro, -plus)
https://fundedtradermarkets.com/faq/category/general-trading-rules
https://fundedtradermarkets.com/faq/category/payments-and-withdrawals
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

NEW_YORK = ZoneInfo("America/New_York")
MIN_HOLD = timedelta(minutes=1)            # profit of anything shorter is voided
ROLLOVER_GUARD = timedelta(minutes=5)      # no opening just before / closing just after 17:00 NY


@dataclass(frozen=True)
class Program:
    name: str
    overall_pct: float                     # trails the highest balance
    drawdown_type: str
    first_split: float
    max_floating_loss_pct: float = math.inf
    daily_pct: float = 0.03
    consistency: float = 0.15              # best day / total profit
    min_days: int = 5                      # days with at least min_day_pct profit
    min_day_pct: float = 0.005
    min_profit_pct: float = 0.01


PROGRAMS = {
    "instant_standard": Program("Instant Standard", 0.05, "trailing", 0.50),
    "instant_pro": Program("Instant Pro", 0.03, "trailing", 0.50),
    "instant_plus": Program("Instant Plus", 0.06, "trailing_lock", 0.80, 0.01),
}


@dataclass(frozen=True)
class PayoutStatus:
    eligible: bool
    profit: float
    qualifying_days: int
    best_day: float
    required_profit: float                 # total profit at which every rule could hold today
    missing: tuple[str, ...]


def payout_status(p: Program, initial: float, balance: float, daily: list[float]) -> PayoutStatus:
    """`daily` holds the change in balance of each trading day, 17:00 to 17:00 New York."""
    profit = balance - initial
    day_min = p.min_day_pct * initial
    days = sum(d >= day_min - 1e-9 for d in daily)
    best = max([0.0, *daily])
    required = max(p.min_profit_pct * initial, best / p.consistency)
    if days < p.min_days:                  # a day still to come will be at least day_min
        required = max(required, day_min / p.consistency)
    missing = []
    if days < p.min_days:
        missing.append(f"{p.min_days - days} more days of at least ${day_min:.0f}")
    if profit < required - 1e-9:
        missing.append(f"${required - profit:.0f} more profit")
    return PayoutStatus(not missing, profit, days, best, required, tuple(missing))


def minimum_payout_profit(p: Program, initial: float) -> float:
    """Smallest total profit that can satisfy every payout rule at once."""
    return max(p.min_profit_pct * initial, p.min_day_pct * initial / p.consistency)


def _rollover(t: datetime) -> datetime:
    return t.replace(hour=17, minute=0, second=0, microsecond=0)


def may_open(now: datetime) -> tuple[bool, str]:
    t = now.astimezone(NEW_YORK)
    if timedelta(0) <= _rollover(t) - t <= ROLLOVER_GUARD:
        return False, "within 5 minutes before rollover"
    return True, "ok"


def may_close(now: datetime, opened: datetime, pnl: float, *, protective: bool) -> tuple[bool, str]:
    """Discretionary closes only. A protective exit is never blocked by a payout rule."""
    if protective:
        return True, "ok"
    if pnl > 0 and now - opened < MIN_HOLD:
        return False, "profit would be voided: held under 1 minute"
    t = now.astimezone(NEW_YORK)
    if (pnl > 0 and timedelta(0) <= t - _rollover(t) <= ROLLOVER_GUARD
            and timedelta(0) <= _rollover(t) - opened.astimezone(NEW_YORK) <= ROLLOVER_GUARD):
        return False, "gap trading: opened just before and closed just after rollover"
    return True, "ok"


def must_flatten(now: datetime, partially_closed: bool, margin: timedelta = timedelta(minutes=15)) -> bool:
    """A position that was partly closed may not be carried into the next trading day."""
    t = now.astimezone(NEW_YORK)
    return partially_closed and timedelta(0) <= _rollover(t) - t <= margin
