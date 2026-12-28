# Round 2: the Instant account and the last candidate

**Verdict: still no strategy to trade.** The one survivor of round 1 made nothing on ten years of
prices it had never seen. Separately, the Instant payout rules make "$300 in three days"
unpayable, whatever the strategy. Figures: `round2.json`, from `python research/round2.py`.

## The candidate failed

USDJPY, H1 session breakout, 3 R target, 2010-2019:

| | Trades | Average per trade | 95% range |
|---|---:|---:|---:|
| Normal costs | 1,392 | -0.01 R | -0.09 to +0.07 |
| Stressed costs | 1,394 | -0.09 R | -0.17 to 0.00 |

All 60 H1 swing variants were also run on unseen 2016-2019 prices, for all four symbols: 8 were
above zero, 0 statistically profitable, median -0.07 R. Together with round 1, the H1 rules have
now failed on 2016-2019, 2020-2023 and 2024-2026.

## What the firm's rules require

From the FAQ of fundedtradermarkets.com, read 28 December 2026. Encoded in `apex/firm.py`.

| Rule | Instant accounts |
|---|---|
| Overall drawdown, trailing the highest balance | Standard 5%, Pro 3%, Plus 6% (stops trailing at the starting balance) |
| Daily drawdown | 3% ($750) |
| Payout: qualifying days | At least 5 days with 0.5% profit or more ($125, if it is measured on the starting balance) |
| Payout: consistency | Best day at most 15% of total profit |
| Payout: minimum profit | 1% ($250) |
| First reward split | Standard and Pro 50%, Plus 80% |
| Trading bots | Allowed, except high-frequency, news-scalping, tick-scalping, arbitrage and similar |
| Trades held under 1 minute | Profit voided |
| Partial close | The rest must be closed the same trading day |
| 5 minutes either side of rollover | Opening before and closing after is prohibited |
| MT5 connection | No US IP address, so the VPS must be outside the US |
| Strategy | The Terms prohibit "any third-party strategy, off-the-shelf strategy" |

### The smallest possible payout

Five days of $125 and a best day of at most 15% mean total profit of at least
$125 / 0.15 = **$833 above the $25,000 starting balance**.

Having $400 left also means the balance is below the start, unless it was higher before. If it
never went above $25,000:

| Version | Balance today | To get back to $25,000 | To the first payout |
|---|---:|---:|---:|
| Pro | $24,650 | $350 | $1,183 |
| Standard | $24,150 | $850 | $1,683 |
| Plus | $23,900 | $1,100 | $1,933 |

## Chance of a first payout

Instant Pro, four trades a day at 2:1, up to 250 trading days, stopping each day at +$125. The
edges are **assumed**. Lost means the account is closed or the risk controller has shut it down.

| Assumed win rate | Risk per trade | Payout | Lost | Typical trading days |
|---:|---|---:|---:|---:|
| 33% (no edge, as measured) | Section 7 limits | 0.5% | 97% | - |
| 33% | $25 | 8% | 90% | - |
| 33% | $60 | 5% | 95% | - |
| 40% | Section 7 limits | 60% | 19% | 163 |
| 40% | $25 | 93% | 8% | 88 |
| 40% | $60 | 46% | 54% | 34 |
| 50% | $25 | 99.9% | 0.1% | 39 |

The account is an Instant **Standard** (confirmed after this table was made). Its odds are close:
6% at best without an edge, and 94% in about 109 trading days at a 40% win rate with $25 risk.

The edge decides the outcome. Without one, no choice of risk gets past 8%. With even a modest one,
about $25 a trade would beat both the cautious section 7 limits and aggressive sizing.

"No edge" here means zero after costs. The tested strategies were mostly worse than that.

## Changes to the design

- `PARTIAL_CLOSE` is limited to positions that close the same day.
- The kernel stops opening trades once a day reaches +$125: more would only hurt the 15% rule.
- Module F (post-news trading) must stay well away from the release itself.
- The $100-a-day goal should become $125 days, repeated over weeks.
