# Evidence gate, round 1

**Verdict: do not connect this to the account.** None of the 180 rule variants made money
reliably after costs on data they had not seen. Neither dynamic exits nor a machine-learning
filter changed that. The infrastructure works; the trading advantage has not been found.

Data: Dukascopy bid/ask ticks, January 2020 to April 2026 (gold to March 2026), four symbols,
9.3 million one-minute bars. Rules were designed for 2020-2023 and tested on 2024 onwards.
All figures come from `results.json`; reproduce them with `python research/study.py`.
"R" is the planned loss of one trade, so -0.10 R on a $15 risk is -$1.50 per trade.

## 1. Do the strategies have an edge?

Momentum, failed breakout (liquidity sweep), volatility expansion, mean reversion and session
breakout, on 4 symbols, 3 horizons and 3 targets.

| Test period, 180 variants | Result |
|---|---:|
| Statistically profitable (even before correcting for 180 tries) | 0 |
| Above zero at all | 6 |
| Above zero with stressed costs | 1 |
| Median before costs | +0.01 R |
| Median cost | 0.13 R |
| **Median after costs** | **-0.14 R** |
| Median of the same entries with a **coin-flip direction** | -0.14 R |

The rules are indistinguishable from a coin flip, and the coin flip loses the costs.

| Horizon | EURUSD | GBPUSD | USDJPY | XAUUSD |
|---|---:|---:|---:|---:|
| M5 signals, up to 30 min | -0.20 | -0.24 | -0.18 | -0.19 |
| M15 signals, up to 4 h | -0.14 | -0.16 | -0.10 | -0.12 |
| H1 signals, up to 2 days | -0.07 | -0.08 | -0.04 | -0.07 |

(mean R per trade after costs, test period)

The best variant of the design period (USDJPY H1 volatility expansion, 3 R target) went from
+0.13 R to -0.12 R on unseen data. This is what choosing the best backtest usually buys.

The only variant positive in both periods and under stress is the USDJPY H1 session breakout
with a 3 R target: +0.07 R, but with a t-statistic of 0.8 over 327 trades. One survivor out of
180 is what luck produces. It is a candidate for more data, not for money. (It then failed: see
[round 2](ROUND2.md).)

## 2. Why the 2-30 minute horizon is the hardest place to look

How often a direction call must be right just to pay spread, slippage and commission:

| Holding time | EURUSD | GBPUSD | USDJPY | XAUUSD |
|---|---:|---:|---:|---:|
| 5 min | 76% | 78% | 75% | 69% |
| 15 min | 65% | 66% | 64% | 61% |
| 30 min | 61% | 62% | 60% | 58% |
| 1 h | 58% | 58% | 57% | 56% |
| 4 h | 54% | 54% | 54% | 53% |
| 1 day | 52% | 52% | 51% | 51% |

These are direction calls closed on time, not target-before-stop probabilities. The design's
example assumes a 61% chance of hitting a target twice as far as the stop; without an edge that
chance is about 33%. In the tests, the 2 R variants closed in profit (target or time exit)
29% to 42% of the time.

## 3. Does dynamic management create profit?

This was the design's central hypothesis. Same entries, six exit policies, test period:

| Policy | M5 | M15 | H1 | Outcome spread vs fixed (H1) |
|---|---:|---:|---:|---:|
| Fixed stop and target | -0.213 | -0.129 | -0.071 | - |
| Move stop to breakeven | -0.214 | -0.130 | -0.077 | -12% |
| Half off at 1 R | -0.214 | -0.133 | -0.076 | -23% |
| Trailing stop | -0.213 | -0.130 | -0.085 | -28% |
| "Would I still want this?" exit | -0.217 | -0.136 | -0.069 | -19% |
| All combined | -0.216 | -0.136 | -0.079 | -32% |

**No policy improved the average result by a statistically meaningful amount.** What management
does do is narrow the spread of outcomes by up to a third. That is worth having once an edge
exists, because it allows survival at the same expected profit. It cannot create the edge.

## 4. Does machine learning rescue the rules?

LightGBM, 14 market features, retrained every six months on the past only. Trading only when it
predicted a profit: negative in all 12 symbol/horizon combinations. Its favourite 5% of trades:
positive in 2 of 12, neither significant (t = 0.7 and 0.2). That 5% cut-off was computed over
the whole period, which flatters it. The one hint of real information is USDJPY on M5 and M15
(rank correlation 0.14 and 0.10), not enough to pay costs.

## 5. What the $400 account can do

Four trades a day, 2:1 payoff, one loss in a hundred gapping to 3 R, played through the actual
risk kernel with the section 7 limits. These edges are **assumed**; section 1 found none.

| Assumed win rate | Average after 3 days | $300+ in 3 days | $100+ on each of 3 days | $300+ in 20 days | Losing after 20 days |
|---:|---:|---:|---:|---:|---:|
| 33% (no edge) | -$2 | 0% | 0% | 7% | 68% |
| 40% | +$30 | 0.3% | 0% | 33% | 28% |
| 50% | +$89 | 2% | 0.1% | 88% | 2% |
| 60% | +$158 | 8% | 0.3% | 99.8% | 0% |

The design's 22.5% chance of $300 in three days at a 60% win rate ignores its own risk limits, as
it says. With them it is 8%. **The $100-a-day goal and the section 7 limits cannot both hold**: at
$15 of risk per trade, a $100 day needs four winners out of four. Raising the risk does not fix this
while the measured edge is zero or below; it only ends the account sooner.

The limits do their job: no simulated run reached the firm's floor. That is 4,000 runs under
simple assumptions, not a guarantee against a large gap.

## Limits of this study

- Dukascopy spreads stand in for the prop firm's, which are probably wider. That would make
  every result worse.
- Commission of $7 per lot is taken as round turn. "Per side" is in the stressed figures.
- Not tested: cross-market divergence, post-news trading (needs an economic calendar), indices,
  and any parameters other than the conventional ones.
- The test period has now been looked at. New ideas need data after April 2026, or shadow trading.
