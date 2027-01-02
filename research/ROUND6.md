# Round 6: currency factors from thirteen papers

**Verdict: no proven edge on the seven major currencies after retail costs.** The best idea of the list is carry,
and it earns about what a retail broker keeps. The combined agent has an expected result near zero, so it is for a
demo account. Figures: `round6.json`, from `python research/round6.py`.

Rules and settings were written down before the first run. The papers were used through their abstracts and public
summaries, not their full texts.

## What each paper became

| Paper | What was built or tested |
|---|---|
| 1. Currency momentum (Menkhoff et al. 2012) | Brain "Momentum": buy the 2 strongest currencies, sell the 2 weakest, monthly |
| 2. Time series momentum (Moskowitz et al. 2012) | Brain "Trend": direction of the past 12 months, equal risk |
| 3. Common risk factors (Lustig et al. 2011) | Brains "Carry" (interest rates) and "Dollar" |
| 4. Carry crashes (Brunnermeier et al. 2009) | The carry brain stands aside when currencies get nervous |
| 5. Order flow (Evans & Lyons 2002) | **Not possible**: needs the trades between banks, which MT5 does not show |
| 6. Orders at round numbers (Osler 2001) | Tested on one-minute prices, see below |
| 7. Execution algorithms (BIS 2020) | The agent trades from 3:00 to 11:00 New York, when spreads are low |
| 8. Optimal execution (Almgren & Chriss 2001) | Not needed: splitting orders helps funds, not orders of 0.05 lots |
| 9. Backtest overfitting (Bailey et al. 2015) | `apex/validation.py`, applied to everything here |
| 10. Deflated Sharpe ratio (Bailey & Lopez de Prado 2014) | the same |
| 11. Reality check (White 2000) | the same |
| 12, 13. Chart rules (Hsu et al. 2016, Kuang et al. 2014) | 158 chart rules and their opposites |

## Results, January 2010 to March 2025

Seven currencies against the dollar. Costs: 0.03% per round trip, and 1% a year kept by the broker on the interest.
The Sharpe ratio is yearly profit divided by yearly ups and downs; funds live on 0.5 to 1.

| | Sharpe before costs | Sharpe after costs | 2010-2017 | 2017-2025 |
|---|---:|---:|---:|---:|
| Momentum, 1 month | 0.05 | -0.25 | 0.12 | -0.76 |
| Trend, 12 months | 0.01 | -0.21 | -0.20 | -0.22 |
| Carry | 0.31 | 0.09 | 0.24 | -0.14 |
| **Carry without nervous times** | 0.35 | 0.12 | 0.27 | -0.12 |
| Dollar | 0.03 | -0.11 | -0.42 | 0.23 |
| **Council of the four (the agent)** | 0.18 | -0.07 | 0.03 | -0.21 |
| Council that learns from past results | 0.09 | -0.20 | 0.03 | -0.51 |

- **The papers' own tests say no.** Reality check for the 12 strategies: 91% chance that luck alone gives a best one
  this good. Deflated Sharpe ratio of the best: 12%, where 95% is needed.
- **Chart rules:** the best of 316 has a Sharpe of 0.51, and a 37% chance of being luck. The median is -0.27.
- **Round numbers:** after a touch the price turns back by half a pip on average, about what the spread costs, and
  less at round levels than at others. Osler's pattern from 1999-2000 is not something to trade here.
- **Spreads:** in the hour from 17:00 New York they are five to six times as wide as in the cheap hours.

**A year on a $25,000 demo account**, 170 starting months: typically -$20, from -$1,090 (worst 5%) to +$1,220
(best 5%). 49% of the years ended in profit. The largest fall from a top was 14%; the agent stops for good at 10%.

## Why the papers look better than this

Their momentum profits came largely from small currencies with high costs, their data is older, and they pay bank
prices. This test has only the seven majors, recent years and retail costs.

Even a true Sharpe of 0.5 needs about 16 years to be proven at the usual level. A few months of demo show whether
the program works, not whether the strategy does.

## Limits

- Central bank rates stand in for market rates. For the euro that is the deposit rate from 2009. Real swaps differ
  by broker and must be compared on the demo.
- Daily prices end in March 2025.
- The MT5 agent uses today's interest rates for the past year as well. Apart from that it decides exactly as the study.
