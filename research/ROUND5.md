# Round 5: the self-learning agent

**Verdict: the machine works, the market edge is still missing.** The agent is ready for a demo account
and is not fit for the account with $400 left. Figures: `round5.json`, from `python research/round5.py`.

The replay runs the live agent's own code (`mt5/RiskGuard/AgentCore.mqh`), not a copy of it.

## How it works

- **Eight brains** look at every one-hour bar: breakout, momentum, pullback, reversion, false break,
  squeeze, London open, exhaustion. Several contradict each other on purpose.
- **A memory** follows every brain on paper, per market and per mood (calm or nervous, trending or not).
  After 60 trades a result counts half, so it follows the market as it changes.
- **A council** picks the brain that does best in the present mood, unless the others outvote it.
- **RiskGuard** decides how much may be risked. The agent cannot go around it.

All settings were fixed before the first replay and not changed afterwards.

## Results, January 2018 to April 2026

EURUSD, GBPUSD, USDJPY and gold. 2016 and 2017 were only used for learning. "R" is the planned loss of a trade.

| | Trades | Average | 95% range | Profit factor |
|---|---:|---:|---:|---:|
| Every opinion traded, no selection | 43,355 | -0.08 R | -0.09 to -0.07 | 0.88 |
| **Agent, learning mode** | 5,962 | -0.04 R | -0.08 to -0.01 | 0.93 |
| **Agent, proof mode** | 205 | +0.03 R | -0.15 to +0.21 | 1.06 |
| Learning mode, double costs | 3,112 | -0.07 R | -0.11 to -0.02 | 0.90 |
| Learning mode, no costs at all | 9,178 | +0.01 R | -0.02 to +0.04 | 1.02 |

Adapting nearly halves the loss per trade, and demanding proof brings it to about zero. Neither is a profit:
the range of proof mode includes clear losses. In an artificial market with real trends the same code does
find them and wins, so the lack of profit comes from the prices, not from a broken program.

**A year on a $25,000 demo account** under RiskGuard's limits, started in each of 88 months: typically
-$265, from -$708 (worst 5%) to +$170 (best 5%). 17% of the years ended in profit.

## What the demo is for

It shows real spreads, slippage and fills, and whether the whole system runs for weeks without a fault.
It is also the place to try better brains. It is not a formality before real money: on these figures the
agent should be expected to lose slowly.

## Limits

- Fills are simulated on one-hour bars; if stop and target are in the same bar, the stop counts.
- The news filter cannot be replayed, and the dollar figures ignore floating losses.
- Four markets only.
