# APEX

Research and risk foundation for an autonomous trading agent on a $25,000 prop-firm account
with $400 of drawdown left.

**Status: six rounds of the evidence gate failed.** No tested strategy has a proven advantage
after costs. The agents that trade by themselves are therefore for demo accounts only. See [round 1](research/REPORT.md),
[round 2, with the Instant account rules](research/ROUND2.md),
[round 3, daily trend following](research/ROUND3.md),
[round 4, a fund-style portfolio](research/ROUND4.md),
[round 5, the self-learning agent](research/ROUND5.md) and
[round 6, currency factors from thirteen papers](research/ROUND6.md).

**[Risk guard for MT5](mt5/README.md)**: watches the trades you place yourself, keeps them inside
the limits and reports to Telegram. Tested here against a simulated broker only; it still has to be
compiled in MetaEditor and tried on a demo account.

**[APEX agent for MT5](mt5/AGENT.md)** (guide in French): eight brains, a memory and a council that trade by
themselves on a demo account, under the risk guard. On past prices it loses slightly.

**[ApexMacro for MT5](mt5/MACRO.md)** (guide in French): momentum, trend, carry and dollar on seven currencies,
after academic papers, on a demo account of its own. On past prices its result is about zero.

| Part | What it does |
|---|---|
| `apex/risk.py` | Risk kernel. The only code that decides a position size; no strategy or model can override it |
| `apex/firm.py` | The firm's Instant account rules: payout eligibility, holding time, rollover |
| `config/account.toml` | Account state and limits. **Lines marked ASSUMED need your real values** |
| `apex/data.py` | Downloads ticks and builds one-minute bars with separate bid and ask |
| `apex/strategies.py` | The five hypotheses, as plain rules |
| `apex/engine.py` | Pessimistic trade simulator with six exit policies |
| `apex/montecarlo.py` | Plays a given edge through the risk kernel |
| `research/study.py` | Round 1; writes `research/results.json` |
| `apex/daily.py`, `research/round3.py` | Round 3: daily bars for 36 markets and trend rules |
| `apex/portfolio.py`, `research/round4.py` | Round 4: 20 signals on 36 markets, combined like a fund |
| `research/round2.py` | Round 2 on older, unseen prices, and the payout odds |
| `mt5/RiskGuard/` | The risk guard and its Telegram bridge, for MT5 |
| `apex/currency.py`, `research/round6.py` | Round 6: the papers' currency strategies on prices and central bank rates |
| `apex/validation.py` | Deflated Sharpe ratio, probability of overfitting, reality check |
| `apex/levels.py` | Round numbers and the spread by hour |
| `apex/agent.py`, `research/round5.py` | Round 5: replays the live agent's own code on ten years of prices |
| `tests/mt5/` | A simulated MT5 terminal that runs the real guard code in the tests |

## Run it

```bash
pip install -e ".[dev]"
```

```bash
python -m pytest
```

```bash
python -m apex.data
```

```bash
python research/study.py
```

The download reads several gigabytes of ticks and keeps about 270 MB in `data/`. The study then
takes about a minute.

## What a strategy must do to go live

Every line, on data not used to design it:

1. Positive average result after costs, still significant after correcting for the number of tries.
2. Profit factor above 1.30.
3. Still positive with stressed costs (spread x1.5, slippage x2, commission x2).
4. Estimated chance of losing the account over three days below 1%.
5. The same behaviour in shadow trading on the firm's own MT5 prices.
