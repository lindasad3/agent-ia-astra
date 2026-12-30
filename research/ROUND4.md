# Round 4: trading like a systematic fund

**Verdict: the method works as machinery, but it finds no edge we can use.** Twenty published
signals on 36 markets, combined with equal risk, lose slightly after costs. Figures: `round4.json`,
from `python research/round4.py`.

## What was built

What large systematic funds do and an ordinary account can copy: many weak signals, many markets,
positions sized by volatility, small adjustments skipped to save costs, and models that relearn the
weights every January from past data only. Speed, paid data and a large loss allowance cannot be copied.

All signals, their signs and the settings were fixed before any result was seen. Daily bars, 2010 to
March 2025; decisions at the close, trades at the next open.

## Results

The Sharpe ratio is yearly return divided by yearly volatility. Many good funds live on 0.5 to 1.
A t-statistic near 2 would be a first sign of an edge.

| Portfolio | Sharpe before costs | After costs | t | With 2% yearly financing |
|---|---:|---:|---:|---:|
| All 20 signals, equal weight | 0.19 | -0.13 | -0.5 | -0.62 |
| Ridge regression (from 2013) | 0.35 | 0.09 | 0.3 | -0.52 |
| Gradient boosting (from 2013) | 0.00 | -0.39 | -1.4 | -1.11 |

**Single signals:** none of the 20 is significant once the number of tries is counted. The best is not
a clever signal: simply holding five stock indices (Sharpe 0.64, t 2.5; 0.48 with financing). That is
the general rise of shares since 2010, not a forecast. Real financing on index CFDs is often higher
than 2%.

**Costs decide.** The day-of-the-week signal has a Sharpe of 0.65 before costs and -0.71 after them.
A fund paying a tenth of the costs might use what a retail account cannot.

**Check of the yardstick:** 40 portfolios with random directions average t = 0.1 before costs, with a
spread of 0.99, as they should.

## How good must an edge be for this account?

Simulated from $24,150 with $400 left, the Instant Standard payout rules, two years at most, and trading
stopped at +$125 a day. Best position size for each edge; costs already deducted from the edge.

| Edge after costs (Sharpe) | Payout | Account closed |
|---|---:|---:|
| 0 (none) | 13% | 86% |
| 0.5 | 27% | 65% |
| 1 (a good fund) | 46% | 47% |
| 2 (exceptional) | 78% | 21% |
| 3 (almost nobody, outside high-speed trading) | 92% | 8% |

This is flattering: steady results, no gaps, any lot size, and only the firm's own limits. The best size
swings the account by $60 to $80 on an average day, above what the risk guard's $50 daily limit allows.

One 0.01 lot in each of the 35 markets with a known contract size already moves about $90 a day, even if
they moved independently. A fund-style book therefore does not fit into $400 at all.

## Errors found and fixed on the way

- **The DAX file contained another index.** From 15 June 2020 to 1 December 2023 it holds the Euro Stoxx 50,
  at a quarter of the price. The pieces are now joined without the false jump. This also changed round 3,
  whose report is corrected; its verdict is the same, with slightly worse figures.
- **Missing prices looked like a calm market**, which produced enormous positions. The first run of this
  round was wrong because of it. Stale markets are now dropped and volatility has a floor of 0.2% a day.
- **The payout simulation raised the closure level too early.** It now stands still until the balance
  passes its old high.

The last two were found after seeing first results, so the settings they added (floor, five days) were not
fixed in advance. The verdict was "no edge" before and after.

## Limits

- Interest-rate differences between currencies (carry), one of the best-documented effects, are not
  tested: there was no reliable rate history among the available data.
- 15 years cannot exclude a small edge. A true Sharpe of 0.5 would only show a t near 2.
- Costs are estimates, and financing is a flat charge.
