"""Trade simulator on bid/ask M1 bars.

Pessimistic by construction:
  * buys fill at the ask, sells at the bid, on the first bar after the signal;
  * if stop and target are both inside one bar, the stop is assumed first;
  * a stop that is gapped through fills at the worse opening price;
  * a stop changed by a management rule only takes effect on the next bar.
"""
from __future__ import annotations

import numpy as np
from numba import njit

FIXED, BREAKEVEN, PARTIAL, TRAIL, REASSESS, DYNAMIC = range(6)
POLICIES = {"fixed": FIXED, "breakeven": BREAKEVEN, "partial": PARTIAL,
            "trail": TRAIL, "reassess": REASSESS, "dynamic": DYNAMIC}


@njit(cache=True)
def simulate(bo, bh, bl, bc, ao, ah, al, ac, minute, entry, direction, stop_dist,
             target_r, max_hold, flat_at, policy, slip_mkt, slip_stop, spread_mult,
             one_at_a_time, bar=5):
    """Returns one row per signal: taken, exit index, pnl, spread cost, slippage, mae, mfe.
    Everything is in price units except the index. `minute` is minutes since the epoch; `bar` is the
    signal timeframe in minutes and sets the cadence of the reassessment rule."""
    n, m = len(entry), len(bo)
    out = np.zeros((n, 7))
    busy_until = -1
    for k in range(n):
        i0, d, sd = entry[k], direction[k], stop_dist[k]
        if i0 >= m or (one_at_a_time and i0 <= busy_until):
            continue
        # Spread stress: push both sides away from the mid.
        half = (spread_mult - 1.0) * 0.5
        s0 = ao[i0] - bo[i0]
        fill = (ao[i0] + half * s0 + slip_mkt) if d > 0 else (bo[i0] - half * s0 - slip_mkt)
        stop, target = fill - d * sd, fill + d * target_r * sd
        size, pnl, spread_cost, slip = 1.0, 0.0, 0.5 * s0 * spread_mult, slip_mkt
        best, worst, moved, scaled = 0.0, 0.0, False, False
        deadline = min(minute[i0] + max_hold, flat_at[k])
        i = i0
        while True:
            s = ao[i] - bo[i]
            if d > 0:
                o, h, l, c = bo[i] - half*s, bh[i] - half*s, bl[i] - half*s, bc[i] - half*s
            else:   # mirror a short so one set of comparisons is enough
                o, h, l, c = -(ao[i] + half*s), -(al[i] + half*s), -(ah[i] + half*s), -(ac[i] + half*s)
            f, st, tg = d * fill, d * stop, d * target
            worst, exit_px, done = min(worst, l - f), 0.0, False
            if l <= st:
                exit_px, done = min(st, o) - slip_stop, True
                slip += size * slip_stop
            else:
                if policy in (PARTIAL, DYNAMIC) and not scaled and h >= f + sd:
                    pnl += 0.5 * sd
                    spread_cost += 0.25 * s * spread_mult
                    size, scaled = 0.5, True
                    stop, moved = fill, True
                if policy not in (TRAIL, DYNAMIC) and h >= tg:
                    exit_px, done = tg, True
            if not done:
                best = max(best, h - f)
                last = i + 1 >= m or minute[i + 1] >= deadline
                if not last and policy in (REASSESS, DYNAMIC):
                    age = minute[i] - minute[i0]
                    if age >= 2 * bar and age % bar == 0 and i >= 3 * bar:
                        # "With no position, would I still want this one?" No, if the
                        # last three signal bars ran against it by more than a third of the risk.
                        now, past = 0.5 * (bc[i] + ac[i]), 0.5 * (bc[i-3*bar] + ac[i-3*bar])
                        last = d * (now - past) < -0.35 * sd
                if last:
                    exit_px, done = c - slip_mkt, True
                    slip += size * slip_mkt
            if done:
                pnl += size * (exit_px - f)
                spread_cost += size * 0.5 * s * spread_mult
                break
            if policy == BREAKEVEN and not moved and best >= sd:
                stop, moved = fill, True
            if policy == TRAIL or (policy == DYNAMIC and scaled):
                stop = d * max(d * stop, f + best - sd)
            i += 1
        busy_until = i
        out[k, 0], out[k, 1], out[k, 2], out[k, 3] = 1.0, i, pnl, spread_cost
        out[k, 4], out[k, 5], out[k, 6] = slip, worst, best
    return out
