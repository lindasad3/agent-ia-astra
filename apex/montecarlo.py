"""What the account does over the next days, given an edge, under the real risk kernel."""
from __future__ import annotations

import copy
from typing import Callable

import numpy as np

from .risk import Proposal, RiskKernel, load_kernel

TYPICAL = Proposal("EURUSD", 1, 1.15, 0.0010)


def play(kernel: RiskKernel, days: list[np.ndarray], proposal: Proposal = TYPICAL) -> np.ndarray:
    """Feed R multiples through the kernel, one trade at a time. Returns daily PnL in USD."""
    pnl = np.zeros(len(days))
    for i, outcomes in enumerate(days):
        if i:
            kernel.new_day()
        start = kernel.account.balance
        for r in outcomes:
            v = kernel.evaluate(proposal)
            if not v.approved:
                break
            kernel.opened("t", v.planned_risk)
            kernel.closed("t", v.planned_risk * float(r))
        pnl[i] = kernel.account.balance - start
    return pnl


def distribution(draw_day: Callable[[np.random.Generator], np.ndarray], n_days: int,
                 sims: int = 4000, seed: int = 0, kernel: RiskKernel | None = None) -> dict:
    rng = np.random.default_rng(seed)
    base = kernel or load_kernel()
    total, worst_left = np.zeros(sims), np.zeros(sims)
    each = np.zeros(sims, bool)
    for s in range(sims):
        k = copy.deepcopy(base)
        daily = play(k, [draw_day(rng) for _ in range(n_days)])
        total[s], worst_left[s] = daily.sum(), k.account.remaining
        each[s] = (daily >= 100).all()
    lock = base.limits.lockdown_remaining
    return {"mean": total.mean(), "p5": np.quantile(total, .05), "median": np.median(total),
            "p95": np.quantile(total, .95), "p_100_every_day": each.mean(),
            "p_300": (total >= 300).mean(), "p_loss": (total < 0).mean(),
            "p_lockdown": (worst_left <= lock + 5).mean(), "p_breach": (worst_left <= 0).mean()}


def coin(win: float, payoff: float = 2.0, trades: int = 4, gap_prob: float = 0.0,
         gap_r: float = 3.0) -> Callable[[np.random.Generator], np.ndarray]:
    """Independent trades: +payoff R or -1 R, with an optional gap through the stop."""
    def draw(rng: np.random.Generator) -> np.ndarray:
        r = np.where(rng.random(trades) < win, payoff, -1.0)
        return np.where((r < 0) & (rng.random(trades) < gap_prob), -gap_r, r)
    return draw
