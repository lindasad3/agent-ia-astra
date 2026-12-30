# Round 3: daily trend following

**Verdict: no edge, and the wrong shape for this account even if there were one.** Figures:
`round3.json`, from `python research/round3.py`.

*Corrected on 30 December 2026: part of the DAX file held another index. See [round 4](ROUND4.md).*

Four textbook rules, none tuned, on 36 of the firm's markets (27 currency pairs, gold, silver,
oil, five indices), daily bars from January 2008 to March 2025, with a stop at two average daily
ranges. "R" is the planned loss of one trade. The portfolio gives every market equal risk.

| Rule | Trades | Average per trade | Whole period (t) | 2008 to mid-2016 (t) | Since mid-2016 (t) |
|---|---:|---:|---:|---:|---:|
| 20-day breakout | 4,981 | -0.06 R | -0.9 | 0.2 | -1.6 |
| 55-day breakout | 2,506 | -0.08 R | -0.6 | 0.5 | -1.7 |
| 3-month momentum | 9,621 | -0.03 R | -0.5 | 1.0 | -2.1 |
| 12-month momentum | 5,190 | -0.03 R | -0.1 | 0.4 | -0.5 |

A t-statistic near 2 would be a first sign of an edge. The highest here is 1.0. Costs are small at
this horizon, so this time they are not the reason: there was simply little trend to collect.

## Why it cannot be paid out on Instant Standard with $400 left

**A payout needs five days of +$125.** With one position at a time and $15 of risk, a trade must
earn 8.3 R to make such a day. Only 0.3% to 0.9% of trades did. At $25 of risk it takes 5 R, reached
by 1% to 2%.

**The smallest position is often too big.** Dollars at risk with 0.01 lot and this stop, at March
2025 volatility: EURUSD $18, GBPJPY $26, gold $80, US100 $210, GER40 $250. Only 12 of the 35 markets
with a published contract size fit a $15 budget.

**Replayed on the account.** The best-looking rule, started in each of 175 months from 2008 to 2022
and followed for two years:

| Risk per trade | Positions at once | Payout | Account lost | Neither |
|---:|---:|---:|---:|---:|
| $15 | 1 | 0% | 1% | 99% |
| $25 | 4 | 0% | 68% | 32% |
| $50 | 4 | 0% | 93% | 7% |

This replay is flattering: it allows fractional lots and ignores floating losses.

## Limits

- 17 years contain few independent trends; a small edge could be missed.
- Broker prices from HistData; costs are estimates; dividends and financing are ignored.
- Data before 2008 was dropped before any result was seen, because it contains false prices.

## Where the three rounds leave us

184 rules, from 5-minute scalps to one-year momentum, on data from 2008 to 2026: none is
reliably profitable after costs. More rules from the same family are unlikely to change that, and
every extra attempt raises the risk of finding one that is only lucky.
