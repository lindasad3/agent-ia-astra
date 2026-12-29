# Risk guard for MT5

You place the trades. The guard watches the account and keeps every trade inside your limits.
It never opens a position and it has no trading strategy.

**Not compiled in MetaEditor or run in MT5 yet.** The logic passes its tests against a simulated
broker. Do the demo test below before you attach it to the real account.

## What it does

| Situation | In ENFORCE mode |
|---|---|
| Trade risks more than allowed | Reduced to the size that fits, or closed if even the smallest lot is too big |
| Trade has no stop loss | You get 30 seconds, then it adds one that fits, or closes the trade |
| Stop loss removed or moved further away | Put back. Moving it closer is always fine |
| Adding to a losing trade | The added trade is closed |
| $50 lost today, or $150 in three trading days | Everything is closed, no new trades |
| $250 or less of drawdown left | Everything is closed, no new trades |
| 2 losing trades in a row, or $125 closed profit today | No new trades until 17:00 New York |
| Partly closed trade near the end of the day | The rest is closed at 16:45 New York, as the firm requires |

The most a single trade may risk is $20 with more than $400 of drawdown left, $15 above $350,
$10 above $300 and $5 above $250. All open trades together may risk $25. "Risk" includes
commission and one spread of slippage.

## What it cannot do

- **Stop you from opening a trade.** MT5 only lets it react after the trade is open, so every refused
  trade still costs its spread and commission. Keep trading while it says BLOCKED and those costs alone
  can end the account. Ask `/size` before you trade.
- **Beat a price gap.** If the market jumps over your stop, the loss can be larger than planned.
- **Work while MT5 is closed, offline, or Algo Trading is off.** If the whole computer goes down you
  get no warning, because the messages come from the same computer. If `/status` gets no answer,
  assume you are not protected.
- **Make a trade profitable.**

## Install

1. In MT5 choose **File > Open Data Folder**, then open `MQL5/Experts`.
2. Copy the whole `RiskGuard` folder from here into it.
3. Double-click `RiskGuard.mq5`. MetaEditor opens. Press **F7**. It must say **0 errors**.
   Do the same with `TelegramBridge.mq5`. If there are errors, send me the text of the Errors tab.
4. In MT5, right-click **Expert Advisors** in the Navigator and choose **Refresh**.
5. Drag **RiskGuard** onto any chart. On the Common tab tick **Allow Algo Trading**. Leave the mode on
   **Alert only**.
6. Press **Algo Trading** in the toolbar so that it is green.

### Telegram

1. In Telegram, open **@BotFather**, send `/newbot` and follow the steps. It gives you a token.
   Anyone who has the token controls the bot: never post it or put it in a shared file.
2. Send any message to your new bot, then open this address in your browser with your token filled in:
   `https://api.telegram.org/bot<TOKEN>/getUpdates`. The number after `"chat":{"id":` is your chat ID.
3. In MT5: **Tools > Options > Expert Advisors**, tick **Allow WebRequest for listed URL** and add
   `https://api.telegram.org`.
4. Open a **second** chart, drag **TelegramBridge** onto it, and fill in the token and your chat ID.

| Command | Answer |
|---|---|
| `/status` | Mode, balance, whether new trades are allowed |
| `/risk` | Remaining drawdown, losses used, what the next trade may risk |
| `/size EURUSD 20` | The most lots for a 20 pip stop. For gold and indices the stop is in price |
| `/positions`, `/payout` | Open trades; progress towards a payout |
| `/pause`, `/resume` | Refuse new trades; `/resume` never lifts a limit |
| `/closeall yes` | Closes everything and deletes pending orders, in both modes |

Only your own private chat is obeyed. Messages older than two minutes are ignored.

## Demo test, before the real account

Open a **demo account with $25,000 that allows several positions per symbol (hedging)**. Remaining
drawdown then starts at the firm's daily limit of $750.

First in **Alert only**:

- [ ] The panel shows the right balance and New York time.
- [ ] A 0.05 lot EURUSD trade with a 10 pip stop: Telegram says "accepted".
- [ ] A 1.00 lot trade with a 10 pip stop: "I WOULD REDUCE IT", and nothing changes.

Close everything and wait for the next trading day. Set the mode to **Enforce**, and set
`InpMaxLosses` to 20 so that your small test losses do not block you:

- [ ] 1.00 lot EURUSD, 10 pip stop: reduced within a second or two.
- [ ] 0.05 lot without a stop: gets one after 30 seconds.
- [ ] Move that stop further away: it goes back.
- [ ] Remove the RiskGuard chart: Telegram warns you within about a minute.
- [ ] `/closeall yes`: everything closes.
- [ ] Set `InpMaxLosses` back to 2. After two losing trades in a row, new ones are refused until 17:00 New York.

## Then on the real account

1. Attach it in **Alert only** first. Send `/risk` and compare **"account closes at"** with your firm's
   dashboard. If it differs, put the dashboard's number in `InpFloorOverride`. A number typed there does
   not rise by itself, so update it after every new highest balance.
2. Ask the firm's support in writing whether a risk-management EA that only reduces and closes your own
   trades is allowed on Instant Standard.
3. Only then switch to **Enforce**, with no trades open. If one is open, the guard judges it like a new
   trade and may reduce or close it.

The firm says the trading IP must not be in the US, which matters if you use a VPS. If the guard was not
running at 17:00 New York while trades were open in profit, it counts that day from the balance, so it
can show slightly more daily room than the firm does.
