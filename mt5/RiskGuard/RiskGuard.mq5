//+------------------------------------------------------------------+
//| RiskGuard.mq5 - protects an account while YOU place the trades.  |
//| It never opens a position. See mt5/README.md before using it.    |
//+------------------------------------------------------------------+
#property copyright "APEX"
#property version   "1.00"
#property description "Risk guard for manual trading on an Instant Standard account."
#property description "Starts in ALERT ONLY mode: it reports and changes nothing."

#include <Trade\Trade.mqh>
#include "GuardCore.mqh"
#include "GuardFiles.mqh"

enum ENUM_GUARD_MODE
  {
   MODE_ALERT_ONLY = 0,   // Alert only: report, change nothing
   MODE_ENFORCE    = 1    // Enforce: fix, reduce or close positions
  };

input group "Mode"
input ENUM_GUARD_MODE InpMode = MODE_ALERT_ONLY;      // What the guard may do
input int    InpStopGraceSeconds   = 30;              // Seconds you have to add a stop loss

input group "Account (Instant Standard)"
input double InpInitialBalance     = 25000.0;         // Starting balance
input double InpOverallBuffer      = 1250.0;          // Overall drawdown, trails the highest balance
input double InpFirmDailyLoss      = 750.0;           // The firm's daily drawdown
input double InpFloorOverride      = 0.0;             // Closure level from your dashboard (0 = work it out)

input group "Limits in dollars"
input double InpLockdownRemaining  = 250.0;           // No trades at or below this remaining drawdown
input double InpMaxDailyLoss       = 50.0;            // Daily loss limit
input double InpMaxThreeDayLoss    = 150.0;           // Three-day loss limit
input double InpMaxOpenRisk        = 25.0;            // Combined risk of all open positions
input int    InpMaxLosses          = 2;               // Losses in a row before stopping for the day
input double InpStopAfterDayProfit = 125.0;           // Stop for the day at this closed profit
input double InpTier1Remaining     = 400.0;           // Above this remaining drawdown...
input double InpTier1Risk          = 20.0;            // ...risk at most this per trade
input double InpTier2Remaining     = 350.0;           // Above this...
input double InpTier2Risk          = 15.0;            // ...at most this
input double InpTier3Remaining     = 300.0;           // Above this...
input double InpTier3Risk          = 10.0;            // ...at most this
input double InpTier4Remaining     = 250.0;           // Above this...
input double InpTier4Risk          = 5.0;             // ...at most this

input group "Costs"
input double InpCommissionPerLot   = 7.0;             // Commission per lot, open and close together
input double InpSlippageSpreads    = 1.0;             // Expected slippage at the stop, in spreads

struct GuardPosition
  {
   ulong             ticket;
   long              id;
   string            symbol;
   int               dir;           // +1 buy, -1 sell
   double            volume;
   double            open;
   double            sl;
   double            tp;
   double            floating;
   long              opened;        // server time
   bool              accepted;
  };

#define RISK_NO_STOP  -1.0
#define RISK_UNKNOWN  -2.0

CTrade        trade;
GuardLimits   g_limits;
GuardFacts    g_facts;
GuardPosition g_pos[];

//--- what the account history says
bool   g_dirty = true;
bool   g_ledgerOk = false;
bool   g_everOk = false;             // the history has matched the balance at least once
int    g_deals = 0;
long   g_mismatchSince = 0;
long   g_ledgerDay = 0;
double g_peak = 0.0;
double g_dayStart[3];                // balance at the start of today and the two days before
int    g_losses = 0;
long   g_pnlDay[];                   // trading days since the last withdrawal...
double g_pnl[];                      // ...and the profit of each
long   g_histId[];                   // every position in the history...
double g_histIn[];                   // ...its opened volume...
double g_histOut[];                  // ...closed volume...
double g_histNet[];                  // ...net result...
string g_histSymbol[];               // ...and symbol

//--- retry and message bookkeeping
ulong  g_tryTicket[];
ulong  g_tryAt[];
string g_noteKey[];
ulong  g_noteAt[];
long   g_today = 0;
int    g_lastBlock = 0;
bool   g_closeAll = false;

//+------------------------------------------------------------------+
//| Small helpers                                                    |
//+------------------------------------------------------------------+
string Key(const string name)
  {
   return StringFormat("RG%I64d_%s", AccountInfoInteger(ACCOUNT_LOGIN), name);
  }

string PosKey(ulong ticket, const string field)
  {
   return Key(StringFormat("P%I64u_%s", ticket, field));
  }

double Recall(const string key, double fallback)
  {
   return GlobalVariableCheck(key) ? GlobalVariableGet(key) : fallback;
  }

// The firm's drawdown is counted on real money, so broker credit is left out.
double Equity()
  {
   return AccountInfoDouble(ACCOUNT_EQUITY) - AccountInfoDouble(ACCOUNT_CREDIT);
  }

string Money(double x)
  {
   return x < 0.0 ? StringFormat("-$%.2f", -x) : StringFormat("$%.2f", x);
  }

// Send a message once; the same key stays quiet for `quietSeconds`.
void Notify(const string key, const string text, int quietSeconds = 600)
  {
   ulong now = GetTickCount64();
   int n = ArraySize(g_noteKey);
   for(int i = 0; i < n; i++)
      if(g_noteKey[i] == key)
        {
         if(now - g_noteAt[i] < (ulong)quietSeconds * 1000)
            return;
         g_noteAt[i] = now;
         n = -1;
         break;
        }
   if(n >= 0)
     {
      ArrayResize(g_noteKey, n + 1);
      ArrayResize(g_noteAt, n + 1);
      g_noteKey[n] = key;
      g_noteAt[n] = now;
     }
   Print("RiskGuard: ", text);
   PutMessage(DIR_OUT, text);
  }

// One attempt per position every three seconds, so that no order is sent twice
// while the terminal is still learning about the first one.
bool Due(ulong ticket)
  {
   ulong now = GetTickCount64();
   int n = ArraySize(g_tryTicket);
   for(int i = 0; i < n; i++)
      if(g_tryTicket[i] == ticket)
        {
         if(now - g_tryAt[i] < 3000)
            return false;
         g_tryAt[i] = now;
         return true;
        }
   ArrayResize(g_tryTicket, n + 1);
   ArrayResize(g_tryAt, n + 1);
   g_tryTicket[n] = ticket;
   g_tryAt[n] = now;
   return true;
  }

//+------------------------------------------------------------------+
//| Time                                                             |
//+------------------------------------------------------------------+
long NewYorkNow()
  {
   long utc = (long)TimeGMT();
   return utc + GuardNewYorkOffset(utc);
  }

// Server time minus New York time, to the nearest quarter of an hour. Most servers keep
// this constant all year, so today's value is used for past deals as well.
long ServerMinusNewYork()
  {
   double diff = (double)((long)TimeTradeServer() - NewYorkNow());
   return (long)MathRound(diff / 900.0) * 900;
  }

//+------------------------------------------------------------------+
//| Account history                                                  |
//+------------------------------------------------------------------+
void AddDayPnl(long day, double amount)
  {
   int n = ArraySize(g_pnlDay);
   if(n == 0 || g_pnlDay[n - 1] != day)
     {
      ArrayResize(g_pnlDay, n + 1);
      ArrayResize(g_pnl, n + 1);
      g_pnlDay[n] = day;
      g_pnl[n] = 0.0;
      n++;
     }
   g_pnl[n - 1] += amount;
  }

int HistoryIndex(long id, bool create)
  {
   int n = ArraySize(g_histId);
   for(int i = n - 1; i >= 0; i--)
      if(g_histId[i] == id)
         return i;
   if(!create)
      return -1;
   ArrayResize(g_histId, n + 1);
   ArrayResize(g_histIn, n + 1);
   ArrayResize(g_histOut, n + 1);
   ArrayResize(g_histNet, n + 1);
   ArrayResize(g_histSymbol, n + 1);
   g_histId[n] = id;
   g_histIn[n] = 0.0;
   g_histOut[n] = 0.0;
   g_histNet[n] = 0.0;
   return n;
  }

// Rebuild everything from the broker's own records, so a restart loses nothing.
void ReadHistory()
  {
   int total = HistorySelect(0, TimeTradeServer() + 86400) ? HistoryDealsTotal() : 0;
   if(total == 0 || total < g_deals)     // not loaded: keep what is already known
     {
      g_ledgerOk = false;
      if(g_mismatchSince == 0)
         g_mismatchSince = (long)TimeLocal();
      return;
     }
   g_deals = total;
   long shift = ServerMinusNewYork();
   long days[3];
   days[0] = g_today;
   days[1] = GuardPreviousDay(days[0]);
   days[2] = GuardPreviousDay(days[1]);
   bool known[3];
   for(int k = 0; k < 3; k++)
      known[k] = false;
   ArrayResize(g_pnlDay, 0);
   ArrayResize(g_pnl, 0);
   ArrayResize(g_histId, 0);
   ArrayResize(g_histIn, 0);
   ArrayResize(g_histOut, 0);
   ArrayResize(g_histNet, 0);
   ArrayResize(g_histSymbol, 0);
   double balance = 0.0;
   g_peak = 0.0;
   g_losses = 0;
   for(int i = 0; i < total; i++)
     {
      ulong deal = HistoryDealGetTicket(i);
      if(deal == 0)
         continue;
      long type = HistoryDealGetInteger(deal, DEAL_TYPE);
      if(type == DEAL_TYPE_CREDIT)
         continue;
      long day = GuardTradingDay((long)HistoryDealGetInteger(deal, DEAL_TIME) - shift);
      double net = HistoryDealGetDouble(deal, DEAL_PROFIT) + HistoryDealGetDouble(deal, DEAL_SWAP)
                   + HistoryDealGetDouble(deal, DEAL_COMMISSION) + HistoryDealGetDouble(deal, DEAL_FEE);
      for(int k = 0; k < 3; k++)
         if(!known[k] && day >= days[k])
           {
            known[k] = true;
            g_dayStart[k] = balance;
           }
      balance += net;
      if(type == DEAL_TYPE_BALANCE)
        {
         // Deposits and withdrawals are neither profit nor loss.
         for(int k = 0; k < 3; k++)
            if(known[k])
               g_dayStart[k] += net;
         if(net < 0.0)             // a payout resets the drawdown and the payout count
           {
            g_peak = balance;
            ArrayResize(g_pnlDay, 0);
            ArrayResize(g_pnl, 0);
           }
         g_peak = MathMax(g_peak, balance);
         continue;
        }
      g_peak = MathMax(g_peak, balance);
      AddDayPnl(day, net);
      if(type != DEAL_TYPE_BUY && type != DEAL_TYPE_SELL)
         continue;
      int h = HistoryIndex(HistoryDealGetInteger(deal, DEAL_POSITION_ID), true);
      double volume = HistoryDealGetDouble(deal, DEAL_VOLUME);
      g_histNet[h] += net;
      g_histSymbol[h] = HistoryDealGetString(deal, DEAL_SYMBOL);
      if(HistoryDealGetInteger(deal, DEAL_ENTRY) == DEAL_ENTRY_IN)
         g_histIn[h] += volume;
      else
        {
         g_histOut[h] += volume;
         if(g_histOut[h] >= g_histIn[h] - 1e-6 && day == g_today)
            g_losses = g_histNet[h] < 0.0 ? g_losses + 1 : 0;
        }
     }
   for(int k = 0; k < 3; k++)
      if(!known[k])
         g_dayStart[k] = balance;
   g_ledgerDay = g_today;
   double missing = AccountInfoDouble(ACCOUNT_BALANCE) - balance;
   g_ledgerOk = MathAbs(missing) < 0.02;
   if(g_ledgerOk)
     {
      g_everOk = true;
      g_dirty = false;
      g_mismatchSince = 0;
      return;
     }
   if(g_mismatchSince == 0)
      g_mismatchSince = (long)TimeLocal();
   if(HistoryBroken())
     {
      // Old deals are missing, but the recent ones still tell how much was lost lately.
      for(int k = 0; k < 3; k++)
         g_dayStart[k] += missing;
      g_peak += missing;
     }
  }

// True when the history has not matched the balance for half a minute.
bool HistoryBroken()
  {
   return !g_ledgerOk && g_mismatchSince > 0 && (long)TimeLocal() - g_mismatchSince > 30;
  }

double DayReference(int k)          // balance or equity at that day's start, whichever is higher
  {
   long day = g_today;
   for(int i = 0; i < k; i++)
      day = GuardPreviousDay(day);
   return g_dayStart[k] + Recall(Key(StringFormat("X%I64d", day)), 0.0);
  }

//+------------------------------------------------------------------+
//| Positions and money at risk                                      |
//+------------------------------------------------------------------+
void ReadPositions()
  {
   ArrayResize(g_pos, 0);
   int total = PositionsTotal();
   for(int i = 0; i < total; i++)
     {
      ulong ticket = PositionGetTicket(i);      // also selects the position
      if(ticket == 0)
         continue;
      int n = ArraySize(g_pos);
      ArrayResize(g_pos, n + 1);
      g_pos[n].ticket = ticket;
      g_pos[n].id = PositionGetInteger(POSITION_IDENTIFIER);
      g_pos[n].symbol = PositionGetString(POSITION_SYMBOL);
      g_pos[n].dir = PositionGetInteger(POSITION_TYPE) == POSITION_TYPE_BUY ? 1 : -1;
      g_pos[n].volume = PositionGetDouble(POSITION_VOLUME);
      g_pos[n].open = PositionGetDouble(POSITION_PRICE_OPEN);
      g_pos[n].sl = PositionGetDouble(POSITION_SL);
      g_pos[n].tp = PositionGetDouble(POSITION_TP);
      g_pos[n].floating = PositionGetDouble(POSITION_PROFIT) + PositionGetDouble(POSITION_SWAP);
      g_pos[n].opened = PositionGetInteger(POSITION_TIME);
      // More volume than was accepted means a new decision is needed.
      g_pos[n].accepted = GlobalVariableCheck(PosKey(ticket, "V"))
                          && g_pos[n].volume <= g_pos[n].dir * GlobalVariableGet(PosKey(ticket, "V")) + 1e-8;
     }
  }

// Loss in dollars when price moves from `from` to `to`, before costs. Negative = profit.
bool LossBetween(const string symbol, int dir, double volume, double from, double to, double &loss)
  {
   double profit = 0.0;
   if(!OrderCalcProfit(dir > 0 ? ORDER_TYPE_BUY : ORDER_TYPE_SELL, symbol, volume, from, to, profit))
      return false;
   loss = -profit;
   return true;
  }

double CostOf(const string symbol, int dir, double volume, double price)
  {
   double slip = 0.0;
   double spread = SymbolInfoDouble(symbol, SYMBOL_ASK) - SymbolInfoDouble(symbol, SYMBOL_BID);
   if(spread > 0.0 && !LossBetween(symbol, dir, volume, price, price - dir * spread * InpSlippageSpreads, slip))
      slip = 0.0;
   return slip + InpCommissionPerLot * volume;
  }

double RiskWithStop(const GuardPosition &p, double sl)
  {
   if(sl <= 0.0)
      return RISK_NO_STOP;
   double loss = 0.0;
   if(!LossBetween(p.symbol, p.dir, p.volume, p.open, sl, loss))
      return RISK_UNKNOWN;
   return MathMax(0.0, loss + CostOf(p.symbol, p.dir, p.volume, p.open));
  }

double AcceptedRisk(ulong ticket)
  {
   return Recall(PosKey(ticket, "R"), 0.0);
  }

void Accept(const GuardPosition &p, double sl, double risk)
  {
   GlobalVariableSet(PosKey(p.ticket, "S"), sl);
   GlobalVariableSet(PosKey(p.ticket, "V"), p.dir * p.volume);      // the sign keeps the direction
   GlobalVariableSet(PosKey(p.ticket, "R"), risk);
   GlobalVariablesFlush();
  }

//+------------------------------------------------------------------+
//| Actions. Everything that changes the account is in this section. |
//+------------------------------------------------------------------+
string Name(const GuardPosition &p)
  {
   return StringFormat("%s %s %.2f lots", p.symbol, p.dir > 0 ? "BUY" : "SELL", p.volume);
  }

string Price(const GuardPosition &p, double price)
  {
   return price > 0.0 ? DoubleToString(price, (int)SymbolInfoInteger(p.symbol, SYMBOL_DIGITS)) : "none";
  }

bool Report(bool ok, const GuardPosition &p, const string done, const string why)
  {
   uint code = trade.ResultRetcode();
   if(ok && (code == TRADE_RETCODE_DONE || code == TRADE_RETCODE_DONE_PARTIAL
             || code == TRADE_RETCODE_PLACED || code == TRADE_RETCODE_NO_CHANGES))
     {
      Notify(done + IntegerToString((long)p.ticket) + why, StringFormat("%s: %s. Reason: %s.", Name(p), done, why), 5);
      return true;
     }
   Notify("fail" + IntegerToString((long)p.ticket),
          StringFormat("PROBLEM. %s could NOT be %s (%s). Reason for trying: %s. Still trying. Please check it yourself.",
                       Name(p), done, trade.ResultRetcodeDescription(), why), 60);
   return false;
  }

// `force` is only used for /closeall, which you ask for yourself.
bool ClosePosition(const GuardPosition &p, const string why, bool force = false)
  {
   if(InpMode == MODE_ALERT_ONLY && !force)
     {
      Notify("close" + IntegerToString((long)p.ticket) + why,
             StringFormat("%s: I WOULD CLOSE this now (alert-only mode). Reason: %s.", Name(p), why), 3600);
      return false;
     }
   if(!Due(p.ticket))
      return false;
   return Report(trade.PositionClose(p.ticket), p, "closed", why);
  }

bool SetStop(const GuardPosition &p, double sl, const string why)
  {
   if(!Due(p.ticket))
      return false;
   return Report(trade.PositionModify(p.ticket, sl, p.tp), p,
                 "given a stop loss at " + Price(p, sl), why);
  }

bool ReduceTo(const GuardPosition &p, double lots, const string why)
  {
   if(!Due(p.ticket))
      return false;
   double extra = MathRound((p.volume - lots) * 1e8) / 1e8;
   bool ok;
   if(AccountInfoInteger(ACCOUNT_MARGIN_MODE) == ACCOUNT_MARGIN_MODE_RETAIL_HEDGING)
      ok = trade.PositionClosePartial(p.ticket, extra);
   else
     {
      trade.SetTypeFillingBySymbol(p.symbol);
      ok = p.dir > 0 ? trade.Sell(extra, p.symbol) : trade.Buy(extra, p.symbol);
     }
   return Report(ok, p, StringFormat("reduced to %.2f lots", lots), why);
  }

void CloseEverything(const string why, bool force = false)
  {
   for(int i = 0; i < ArraySize(g_pos); i++)
      ClosePosition(g_pos[i], why, force);
  }

void DeletePendingOrders(const string why, bool force = false)
  {
   for(int i = OrdersTotal() - 1; i >= 0; i--)
     {
      ulong ticket = OrderGetTicket(i);
      if(ticket == 0)
         continue;
      if(InpMode == MODE_ALERT_ONLY && !force)
        {
         Notify("order" + IntegerToString((long)ticket), StringFormat("Pending order %I64u: I WOULD DELETE it (alert-only mode). Reason: %s.", ticket, why), 3600);
         continue;
        }
      if(!Due(ticket))
         continue;
      if(trade.OrderDelete(ticket))
         Notify("order" + IntegerToString((long)ticket), StringFormat("Pending order %I64u deleted. Reason: %s.", ticket, why), 5);
      else
         Notify("order" + IntegerToString((long)ticket), StringFormat("PROBLEM. Pending order %I64u could NOT be deleted (%s).", ticket, trade.ResultRetcodeDescription()), 60);
     }
  }

//+------------------------------------------------------------------+
//| The rules                                                        |
//+------------------------------------------------------------------+
void BuildFacts()
  {
   double unjudged = 0.0, risk = 0.0;
   for(int i = 0; i < ArraySize(g_pos); i++)
     {
      if(g_pos[i].accepted)
         risk += AcceptedRisk(g_pos[i].ticket);
      else
         unjudged += g_pos[i].floating;
     }
   g_facts.balance = AccountInfoDouble(ACCOUNT_BALANCE);
   g_facts.equity = Equity() - unjudged;
   double peak = MathMax(g_peak, g_facts.balance);
   g_facts.floorLevel = InpFloorOverride > 0.0
                        ? MathMax(InpFloorOverride, g_facts.balance - InpOverallBuffer)
                        : peak - InpOverallBuffer;
   g_facts.dayRef = DayReference(0);
   g_facts.dayBalance = g_dayStart[0];
   g_facts.dailyFloor = g_facts.dayRef - InpFirmDailyLoss;
   g_facts.threeDayRef = MathMax(g_facts.dayRef, MathMax(DayReference(1), DayReference(2)));
   g_facts.losses = g_losses;
   g_facts.openRisk = risk;
   g_facts.paused = Recall(Key("PAUSE"), 0.0) > 0.0;
  }

// Report and forget positions that no longer exist.
void Forget()
  {
   if(!g_ledgerOk)                  // wait for the closing deal, it holds the result
      return;
   string prefix = Key("P");
   for(int i = GlobalVariablesTotal() - 1; i >= 0; i--)
     {
      string name = GlobalVariableName(i);
      if(StringFind(name, prefix) != 0)
         continue;
      int end = StringFind(name, "_", StringLen(prefix));
      if(end < 0)
         continue;
      ulong ticket = (ulong)StringToInteger(StringSubstr(name, StringLen(prefix), end - StringLen(prefix)));
      bool open = false;
      for(int k = 0; k < ArraySize(g_pos); k++)
         if(g_pos[k].ticket == ticket)
            open = true;
      if(open)
         continue;
      int h = HistoryIndex((long)ticket, false);
      if(h >= 0 && StringSubstr(name, end) == "_V")
         Notify("closed" + IntegerToString((long)ticket),
                StringFormat("%s closed: %s. Remaining drawdown: %s.", g_histSymbol[h], Money(g_histNet[h]), Money(GuardRemaining(g_facts))), 5);
      GlobalVariableDel(name);
     }
  }

// No new trade at all, whatever its size? Returns the reason, or 0.
int Blocked()
  {
   GuardFacts f = g_facts;
   f.openRisk = 0.0;
   int reason = 0;
   return GuardBudget(g_limits, f, reason) <= 0.0 ? reason : 0;
  }

// Last line of defence: stops can be gapped, so watch the equity itself.
bool EquityLimits()
  {
   double equity = Equity();
   double worst = MathMin(g_facts.balance, equity);
   string why = "";
   if(worst - MathMax(g_facts.floorLevel, g_facts.dailyFloor) <= g_limits.lockdown)
      why = "remaining drawdown is down to " + Money(worst - MathMax(g_facts.floorLevel, g_facts.dailyFloor));
   else if(g_facts.dayRef - worst >= g_limits.maxDaily)
      why = "daily loss limit reached";
   else if(g_facts.threeDayRef - worst >= g_limits.maxThreeDay)
      why = "three-day loss limit reached";
   if(why == "")
      return false;
   CloseEverything(why);
   return ArraySize(g_pos) > 0;
  }

void KeepAccepted(int i)
  {
   ulong ticket = g_pos[i].ticket;
   double agreed = GlobalVariableGet(PosKey(ticket, "S"));
   double sl = g_pos[i].sl;
   int dir = g_pos[i].dir;
   double half = 0.5 * SymbolInfoDouble(g_pos[i].symbol, SYMBOL_POINT);
   if(agreed <= 0.0)                // only in alert-only mode, already reported
     {
      double first = RiskWithStop(g_pos[i], sl);
      if(first >= 0.0)
         Accept(g_pos[i], sl, first);
      return;
     }
   if(sl > 0.0 && dir * (sl - agreed) >= -half)
     {
      // Unchanged or tighter. Remember the better stop and the smaller risk.
      if(dir * (sl - agreed) > half || g_pos[i].volume < dir * GlobalVariableGet(PosKey(ticket, "V")) - 1e-8)
        {
         double risk = RiskWithStop(g_pos[i], sl);
         if(risk >= 0.0)
            Accept(g_pos[i], sl, risk);
        }
      return;
     }
   string why = sl > 0.0 ? "the stop loss was moved further away" : "the stop loss was removed";
   if(InpMode == MODE_ALERT_ONLY)
     {
      Notify("wide" + IntegerToString((long)ticket), StringFormat("%s: I WOULD PUT THE STOP BACK (alert-only mode). Reason: %s.", Name(g_pos[i]), why), 3600);
      return;
     }
   double price = SymbolInfoDouble(g_pos[i].symbol, dir > 0 ? SYMBOL_BID : SYMBOL_ASK);
   double level = SymbolInfoInteger(g_pos[i].symbol, SYMBOL_TRADE_STOPS_LEVEL) * SymbolInfoDouble(g_pos[i].symbol, SYMBOL_POINT);
   if(dir * (price - agreed) <= level)
      ClosePosition(g_pos[i], why + " and price is already at the agreed level");
   else
      SetStop(g_pos[i], agreed, why);
  }

// A stop loss that keeps a position without one inside the budget; 0 if impossible.
double AffordableStop(const GuardPosition &p, double budget)
  {
   double point = SymbolInfoDouble(p.symbol, SYMBOL_POINT);
   double tick = SymbolInfoDouble(p.symbol, SYMBOL_TRADE_TICK_SIZE);
   double spread = SymbolInfoDouble(p.symbol, SYMBOL_ASK) - SymbolInfoDouble(p.symbol, SYMBOL_BID);
   double probe = MathMax(100.0 * point, p.open * 0.001), loss = 0.0;
   if(tick <= 0.0)
      tick = point;
   if(!LossBetween(p.symbol, p.dir, p.volume, p.open, p.open - p.dir * probe, loss) || loss <= 0.0)
      return 0.0;
   double distance = (0.97 * budget - CostOf(p.symbol, p.dir, p.volume, p.open)) * probe / loss;
   distance = MathFloor(distance / tick) * tick;
   if(distance < 3.0 * spread || distance <= 0.0)
      return 0.0;
   double sl = NormalizeDouble(p.open - p.dir * distance, (int)SymbolInfoInteger(p.symbol, SYMBOL_DIGITS));
   double price = SymbolInfoDouble(p.symbol, p.dir > 0 ? SYMBOL_BID : SYMBOL_ASK);
   double level = SymbolInfoInteger(p.symbol, SYMBOL_TRADE_STOPS_LEVEL) * point;
   return p.dir * (price - sl) > level ? sl : 0.0;
  }

bool AddsToLoser(int i)
  {
   for(int k = 0; k < ArraySize(g_pos); k++)
      if(k != i && g_pos[k].accepted && g_pos[k].symbol == g_pos[i].symbol
         && g_pos[k].dir == g_pos[i].dir && g_pos[k].floating < 0.0)
         return true;
   return false;
  }

// Judge a position the guard has not accepted yet.
void JudgeNew(int i)
  {
   long age = (long)TimeTradeServer() - g_pos[i].opened;
   int reason = 0;
   double budget = GuardBudget(g_limits, g_facts, reason);
   double risk = RiskWithStop(g_pos[i], g_pos[i].sl);
   bool alertOnly = InpMode == MODE_ALERT_ONLY;
   if(HistoryBroken() && InpFloorOverride <= 0.0)
     {
      ClosePosition(g_pos[i], "the account history is incomplete, so your limits are unknown. Set InpFloorOverride");
      return;
     }
   if(budget <= 0.0)
     {
      ClosePosition(g_pos[i], "no new trades: " + GuardReason(reason));
      if(alertOnly)
         Accept(g_pos[i], g_pos[i].sl, MathMax(0.0, risk));
      return;
     }
   double before = g_pos[i].dir * Recall(PosKey(g_pos[i].ticket, "V"), 0.0);
   if(before > 0.0 && g_pos[i].volume > before + 1e-8 && g_pos[i].floating < 0.0 && !alertOnly)
     {
      ReduceTo(g_pos[i], before, "it was enlarged while losing");
      return;
     }
   if(AddsToLoser(i))
     {
      ClosePosition(g_pos[i], "it adds to a losing position");
      if(alertOnly)
         Accept(g_pos[i], g_pos[i].sl, MathMax(0.0, risk));
      return;
     }
   if(risk == RISK_UNKNOWN)
     {
      if(age > 15)
         ClosePosition(g_pos[i], "its risk cannot be calculated");
      return;
     }
   if(risk == RISK_NO_STOP)
     {
      if(-g_pos[i].floating >= budget)
        {
         ClosePosition(g_pos[i], "it has no stop loss and has already lost " + Money(-g_pos[i].floating));
         return;
        }
      g_facts.openRisk += budget;              // assume the worst until it has a stop
      if(age < InpStopGraceSeconds)
        {
         Notify("nostop" + IntegerToString((long)g_pos[i].ticket),
                StringFormat("%s has no stop loss. You have %d seconds to add one.", Name(g_pos[i]), InpStopGraceSeconds), 3600);
         return;
        }
      double sl = AffordableStop(g_pos[i], budget);
      if(alertOnly)
        {
         Notify("addstop" + IntegerToString((long)g_pos[i].ticket),
                StringFormat("%s has no stop loss: I WOULD ADD ONE OR CLOSE IT (alert-only mode).", Name(g_pos[i])), 3600);
         return;
        }
      if(sl > 0.0)
         SetStop(g_pos[i], sl, "it had no stop loss");
      else
         ClosePosition(g_pos[i], "it had no stop loss and is too large for one within " + Money(budget));
      return;
     }
   if(risk <= budget + 0.25)                   // a quarter dollar for rounding and spread changes
     {
      Accept(g_pos[i], g_pos[i].sl, risk);
      g_pos[i].accepted = true;
      g_facts.openRisk += risk;
      Notify("ok" + IntegerToString((long)g_pos[i].ticket),
             StringFormat("%s accepted. Entry %s, stop %s, target %s. Planned risk %s of %s allowed.", Name(g_pos[i]),
                          Price(g_pos[i], g_pos[i].open), Price(g_pos[i], g_pos[i].sl), Price(g_pos[i], g_pos[i].tp),
                          Money(risk), Money(budget)), 5);
      return;
     }
   double lots = GuardLots(budget, risk / g_pos[i].volume, SymbolInfoDouble(g_pos[i].symbol, SYMBOL_VOLUME_STEP),
                           SymbolInfoDouble(g_pos[i].symbol, SYMBOL_VOLUME_MIN), SymbolInfoDouble(g_pos[i].symbol, SYMBOL_VOLUME_MAX));
   string why = StringFormat("it risks %s and %s is allowed (%s)", Money(risk), Money(budget), GuardReason(reason));
   g_facts.openRisk += budget;
   if(alertOnly)
     {
      Notify("big" + IntegerToString((long)g_pos[i].ticket),
             StringFormat("%s: I WOULD %s (alert-only mode). Reason: %s.", Name(g_pos[i]),
                          lots > 0.0 ? StringFormat("REDUCE IT TO %.2f LOTS", lots) : "CLOSE IT", why), 3600);
      Accept(g_pos[i], g_pos[i].sl, risk);
      return;
     }
   if(lots > 0.0)
      ReduceTo(g_pos[i], lots, why);
   else
      ClosePosition(g_pos[i], why + ", even with the smallest lot");
  }

// The firm: once partly closed, a position must be fully closed the same trading day.
void PartialRule()
  {
   long left = GuardSecondsToRollover(NewYorkNow());
   if(left > 3600)
      return;
   for(int i = 0; i < ArraySize(g_pos); i++)
     {
      int h = HistoryIndex(g_pos[i].id, false);
      if(h < 0 || g_histOut[h] <= 0.0)
         continue;
      if(left <= 900)
         ClosePosition(g_pos[i], "it was partly closed, and the firm does not allow the rest to stay overnight");
      else
         Notify("partial" + IntegerToString((long)g_pos[i].ticket),
                StringFormat("%s was partly closed today. It must be fully closed before 17:00 New York; I will close it at 16:45.", Name(g_pos[i])), 7200);
     }
  }

//+------------------------------------------------------------------+
//| Reports and commands                                             |
//+------------------------------------------------------------------+
void PayoutNumbers(int &goodDays, double &best, double &profit, double &target)
  {
   goodDays = 0;
   best = 0.0;
   for(int i = 0; i < ArraySize(g_pnl); i++)
     {
      if(g_pnl[i] >= 0.005 * InpInitialBalance - 0.005)
         goodDays++;
      best = MathMax(best, g_pnl[i]);
     }
   profit = AccountInfoDouble(ACCOUNT_BALANCE) - InpInitialBalance;
   target = GuardPayoutTarget(InpInitialBalance, goodDays, best);
  }

string PayoutText()
  {
   int days = 0;
   double best = 0.0, profit = 0.0, target = 0.0;
   PayoutNumbers(days, best, profit, target);
   if(days >= 5 && profit >= target)
      return "PAYOUT: the published conditions look met. Close all trades before requesting it.";
   return StringFormat("PAYOUT\nProfit above the start: %s of %s needed\nDays of $%.0f or more: %d of 5\nBest day: %s (at most 15%% of total profit)",
                       Money(profit), Money(target), 0.005 * InpInitialBalance, days, Money(best));
  }

string RiskText()
  {
   int reason = 0;
   double budget = GuardBudget(g_limits, g_facts, reason);
   double worst = MathMin(g_facts.balance, Equity());
   return StringFormat("RISK\nRemaining drawdown: %s (account closes at %s)\nToday: %s of %s loss used\nThree days: %s of %s loss used\nLosses in a row today: %d of %d\nOpen risk: %s of %s\nNext trade may risk: %s (%s)",
                       Money(worst - MathMax(g_facts.floorLevel, g_facts.dailyFloor)), Money(MathMax(g_facts.floorLevel, g_facts.dailyFloor)),
                       Money(MathMax(0.0, g_facts.dayRef - worst)), Money(g_limits.maxDaily),
                       Money(MathMax(0.0, g_facts.threeDayRef - worst)), Money(g_limits.maxThreeDay),
                       g_facts.losses, g_limits.maxLosses, Money(g_facts.openRisk), Money(g_limits.maxOpenRisk),
                       Money(budget), GuardReason(reason));
  }

string StatusText()
  {
   string mode = InpMode == MODE_ENFORCE ? "ENFORCING" : "ALERT ONLY, nothing is changed";
   if(HistoryBroken())
      mode += "\nWARNING: the account history does not add up to the balance";
   if(!TradingAllowed())
      mode += "\nWARNING: Algo Trading is off, so I cannot act";
   int block = Blocked();
   return StringFormat("STATUS\nMode: %s\nBalance %s, equity %s\nOpen positions: %d\nNew trades: %s\nNew York time: %s", mode,
                       Money(g_facts.balance), Money(Equity()), ArraySize(g_pos),
                       block > 0 ? "BLOCKED, " + GuardReason(block) : "allowed",
                       TimeToString((datetime)NewYorkNow(), TIME_DATE | TIME_MINUTES));
  }

string PositionsText()
  {
   string text = "POSITIONS";
   for(int i = 0; i < ArraySize(g_pos); i++)
      text += StringFormat("\n%s, now %s, planned risk %s", Name(g_pos[i]), Money(g_pos[i].floating),
                           g_pos[i].accepted ? Money(AcceptedRisk(g_pos[i].ticket)) : "not accepted yet");
   return ArraySize(g_pos) > 0 ? text : "No open positions.";
  }

string FindSymbol(const string wanted)
  {
   for(int i = 0; i < SymbolsTotal(false); i++)
     {
      string name = SymbolName(i, false), upper = name, w = wanted;
      StringToUpper(upper);
      StringToUpper(w);
      if(StringFind(upper, w) == 0 && SymbolSelect(name, true))
         return name;
     }
   return "";
  }

double PipSize(const string symbol)
  {
   int digits = (int)SymbolInfoInteger(symbol, SYMBOL_DIGITS);
   double point = SymbolInfoDouble(symbol, SYMBOL_POINT);
   string base = SymbolInfoString(symbol, SYMBOL_CURRENCY_BASE);
   if(base == "XAU" || base == "XAG" || StringFind(symbol, "XA") == 0)
      return 1.0;
   if(digits == 3 || digits == 5)
      return 10.0 * point;
   return digits == 4 ? point : 1.0;
  }

double LotsFor(const string symbol, double distance, double &risk)
  {
   risk = 0.0;
   int reason = 0;
   double price = SymbolInfoDouble(symbol, SYMBOL_ASK), loss = 0.0;
   if(price <= 0.0 || distance <= 0.0 || !LossBetween(symbol, 1, 1.0, price, price - distance, loss))
      return -1.0;
   double perLot = loss + CostOf(symbol, 1, 1.0, price);
   double lots = GuardLots(GuardBudget(g_limits, g_facts, reason), perLot, SymbolInfoDouble(symbol, SYMBOL_VOLUME_STEP),
                           SymbolInfoDouble(symbol, SYMBOL_VOLUME_MIN), SymbolInfoDouble(symbol, SYMBOL_VOLUME_MAX));
   risk = lots * perLot;
   return lots;
  }

string SizeText(const string wanted, double stop)
  {
   string symbol = FindSymbol(wanted);
   if(symbol == "")
      return "I do not know the symbol " + wanted + ".";
   double pip = PipSize(symbol), risk = 0.0;
   double lots = LotsFor(symbol, stop * pip, risk);
   string unit = pip < 1.0 ? "pips" : "in price";
   if(lots < 0.0)
      return "There is no usable price for " + symbol + " right now. Try again in a few seconds.";
   if(lots == 0.0)
      return StringFormat("%s with a stop of %s %s: NO TRADE. Even the smallest lot is over your limit.", symbol, DoubleToString(stop, 1), unit);
   return StringFormat("%s with a stop of %s %s: at most %.2f lots (risk %s).", symbol, DoubleToString(stop, 1), unit, lots, Money(risk));
  }

string Answer(const string message)
  {
   string text = message;
   StringTrimLeft(text);
   StringTrimRight(text);
   StringToLower(text);
   string word[];
   int n = StringSplit(text, ' ', word);
   if(n < 1)
      return "";
   string c = word[0];
   if(c == "/status")
      return StatusText();
   if(c == "/risk")
      return RiskText();
   if(c == "/positions")
      return PositionsText();
   if(c == "/payout")
      return PayoutText();
   if(c == "/size" && n >= 3)
      return SizeText(word[1], StringToDouble(word[2]));
   if(c == "/pause")
     {
      GlobalVariableSet(Key("PAUSE"), 1.0);
      GlobalVariablesFlush();
      return "Paused. New trades will be refused until you send /resume. Open trades stay protected.";
     }
   if(c == "/resume")
     {
      GlobalVariableDel(Key("PAUSE"));
      return "Pause lifted. All risk limits still apply.";
     }
   if(c == "/closeall")
     {
      if(n < 2 || word[1] != "yes")
         return "This closes every position and deletes every pending order. To confirm, send: /closeall yes";
      g_closeAll = true;
      return "Closing everything now.";
     }
   return "Commands:\n/status\n/risk\n/positions\n/payout\n/size EURUSD 20 (stop in pips; for gold and indices, in price)\n/pause and /resume\n/closeall";
  }

void ReadCommands()
  {
   for(int i = 0; i < 5; i++)
     {
      string text = "";
      string file = NextMessage(DIR_IN, text);
      if(file == "" || !FileDelete(file))
         return;
      // The name starts with the time. An old command must not run after a restart.
      long sent = StringToInteger(StringSubstr(file, StringLen(DIR_IN), 10));
      if((long)TimeLocal() - sent > 120)
        {
         PutMessage(DIR_OUT, "Ignored, sent too long ago: " + text);
         continue;
        }
      string reply = Answer(text);
      if(reply != "")
         PutMessage(DIR_OUT, reply);
     }
  }

bool TradingAllowed()
  {
   return TerminalInfoInteger(TERMINAL_TRADE_ALLOWED) && MQLInfoInteger(MQL_TRADE_ALLOWED)
          && AccountInfoInteger(ACCOUNT_TRADE_ALLOWED) && AccountInfoInteger(ACCOUNT_TRADE_EXPERT);
  }

void ShowPanel()
  {
   string text = "RISK GUARD\n\n" + StatusText() + "\n\n" + RiskText() + "\n\n" + PayoutText() + "\n\nLOTS ALLOWED ON " + _Symbol;
   double pip = PipSize(_Symbol), risk = 0.0;
   for(int stop = 10; stop <= 40; stop += 10)
      text += StringFormat("\nstop %d %s: %.2f", stop, pip < 1.0 ? "pips" : "in price", MathMax(0.0, LotsFor(_Symbol, stop * pip, risk)));
   Comment(text);
  }

//+------------------------------------------------------------------+
//| One pass over everything                                         |
//+------------------------------------------------------------------+
void Check()
  {
   GlobalVariableSet("RG_HEARTBEAT", (double)(long)TimeLocal());
   if(!TerminalInfoInteger(TERMINAL_CONNECTED) || AccountInfoInteger(ACCOUNT_LOGIN) == 0 || TimeTradeServer() == 0)
     {
      Notify("offline", "PROBLEM. MT5 is not connected to the broker. I cannot protect the account right now.", 600);
      return;
     }
   long today = GuardTradingDay(NewYorkNow());
   if(today != g_today)
     {
      // At the rollover the firm uses balance or equity, whichever is higher.
      bool live = g_today != 0;
      if(live && !GlobalVariableCheck(Key(StringFormat("X%I64d", today))))
         GlobalVariableSet(Key(StringFormat("X%I64d", today)),
                           MathMax(0.0, Equity() - AccountInfoDouble(ACCOUNT_BALANCE)));
      g_today = today;
      g_dirty = true;
     }
   if(g_dirty || g_ledgerDay != g_today)
      ReadHistory();
   if(!g_everOk && !HistoryBroken())
      return;                                  // the history is still loading
   if(HistoryBroken())
      Notify("history", "PROBLEM. The account history does not add up to the balance. In MT5, show the full account history, or set InpFloorOverride.", 3600);
   ReadPositions();
   BuildFacts();
   Forget();
   if(InpMode == MODE_ENFORCE && !TradingAllowed())
      Notify("algo", "PROBLEM. Algo Trading is switched off, so I cannot protect the account. Switch it on in MT5.", 600);
   ReadCommands();
   BuildFacts();
   if(g_closeAll)
     {
      CloseEverything("you asked for it", true);
      DeletePendingOrders("you asked for it", true);
      if(ArraySize(g_pos) == 0 && OrdersTotal() == 0)
         g_closeAll = false;
      return;
     }
   int block = Blocked();
   if(block != g_lastBlock)
     {
      if(block > 0)
         Notify("block" + IntegerToString(block), "NEW TRADES BLOCKED: " + GuardReason(block) + ".", 60);
      else
         Notify("unblock", "New trades are allowed again.", 60);
      g_lastBlock = block;
     }
   if(block > 0)
      DeletePendingOrders("no new trades: " + GuardReason(block));
   if(EquityLimits())
      return;
   for(int i = 0; i < ArraySize(g_pos); i++)
      if(g_pos[i].accepted)
         KeepAccepted(i);
   BuildFacts();
   if(g_ledgerOk || HistoryBroken())           // a deal may still be on its way: judge in a moment
      for(int i = 0; i < ArraySize(g_pos); i++)
         if(!g_pos[i].accepted)
            JudgeNew(i);
   PartialRule();
  }

int OnInit()
  {
   g_limits.lockdown = InpLockdownRemaining;
   g_limits.maxDaily = InpMaxDailyLoss;
   g_limits.maxThreeDay = InpMaxThreeDayLoss;
   g_limits.maxOpenRisk = InpMaxOpenRisk;
   g_limits.maxLosses = InpMaxLosses;
   g_limits.stopDayProfit = InpStopAfterDayProfit;
   g_limits.tierFloor[0] = InpTier1Remaining;
   g_limits.tierFloor[1] = InpTier2Remaining;
   g_limits.tierFloor[2] = InpTier3Remaining;
   g_limits.tierFloor[3] = InpTier4Remaining;
   g_limits.tierRisk[0] = InpTier1Risk;
   g_limits.tierRisk[1] = InpTier2Risk;
   g_limits.tierRisk[2] = InpTier3Risk;
   g_limits.tierRisk[3] = InpTier4Risk;
   for(int i = 1; i < GUARD_TIERS; i++)
      if(g_limits.tierFloor[i] >= g_limits.tierFloor[i - 1] || g_limits.tierRisk[i] > g_limits.tierRisk[i - 1])
        {
         Print("RiskGuard: tiers must go down, and risk may never rise as the drawdown shrinks.");
         return INIT_PARAMETERS_INCORRECT;
        }
   trade.SetDeviationInPoints(100);      // getting out matters more than the last point
   FolderCreate("RiskGuard");
   FolderCreate("RiskGuard\\out");
   FolderCreate("RiskGuard\\in");
   g_today = 0;                          // MT5 can keep old values when the account is changed
   g_deals = 0;
   g_mismatchSince = 0;
   g_everOk = false;
   g_ledgerOk = false;
   g_closeAll = false;
   g_dirty = true;
   if(!EventSetMillisecondTimer(500))
      return INIT_FAILED;
   PutMessage(DIR_OUT, InpMode == MODE_ENFORCE ? "Risk guard started. Mode: ENFORCING." : "Risk guard started. Mode: ALERT ONLY, nothing is changed.");
   return INIT_SUCCEEDED;
  }

void OnDeinit(const int reason)
  {
   EventKillTimer();
   Comment("");
   GlobalVariablesFlush();
   PutMessage(DIR_OUT, "Risk guard STOPPED. The account is no longer protected.");
  }

ulong g_lastPanel = 0;

void OnTimer()
  {
   Check();
   if(GetTickCount64() - g_lastPanel >= 1000 && (g_everOk || HistoryBroken()))
     {
      g_lastPanel = GetTickCount64();
      ShowPanel();
     }
  }

void OnTick()
  {
   Check();
  }

void OnTrade()
  {
   g_dirty = true;
   Check();
  }
