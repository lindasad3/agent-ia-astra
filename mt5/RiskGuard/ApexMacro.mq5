//+------------------------------------------------------------------+
//| ApexMacro.mq5 - four currency brains from academic research      |
//| (momentum, trend, carry, dollar) on a DEMO account of its own.   |
//| It decides once a day and mostly changes position once a month.  |
//+------------------------------------------------------------------+
#property copyright "APEX"
#property version   "1.00"
#property description "Currency factors from academic papers, for a demo account. Hedging account in dollars."

#include <Trade\Trade.mqh>
#include "GuardCore.mqh"
#include "GuardTime.mqh"
#include "GuardFiles.mqh"
#include "AgentTools.mqh"
#include "MacroCore.mqh"

input long   InpAccount        = 0;            // Number of the DEMO account it may trade on
input double InpScale          = 1.0;          // Size: 1 = about 4% a year of ups and downs
input double InpMaxFallPercent = 10.0;         // Close everything for good after this fall from the top
input bool   InpStartAgain     = false;        // Set to true once to start again after that
// Central bank rates in percent. Update them when a bank changes its rate.
input string InpRates          = "USD=4.125,EUR=2.50,GBP=4.00,AUD=4.85,NZD=3.00,CAD=2.75,CHF=0.00,JPY=1.50";
input string InpRatesChecked   = "2026.12.21"; // Day on which you last checked these rates
input long   InpMagic          = 260830;       // Marks its own trades

#define MAX_LEVERAGE   2.0          // all positions together, in multiples of the account
#define STOP_DAYS     10.0          // emergency stop, in days of usual movement
#define BARS        1500

CTrade    trade;
string    g_symbol[MC_N];
bool      g_dollarFirst[MC_N];      // USDCAD, USDCHF, USDJPY: buying the currency means selling the pair
double    g_diff[];
MacroPlan g_plan;
long      g_planDay = 0;            // the last closed day the plan rests on
ulong     g_nextOrder = 0;
ulong     g_lastPanel = 0;
string    g_problem = "";

string Key(const string name)
  {
   return StringFormat("AM%I64d_%s", AccountInfoInteger(ACCOUNT_LOGIN), name);
  }

bool ReadRates()
  {
   string part[];
   int n = StringSplit(InpRates, ',', part);
   double usd = -999.0;
   double rate[];
   ArrayResize(rate, MC_N);
   ArrayResize(g_diff, MC_N);
   for(int i = 0; i < MC_N; i++)
      rate[i] = -999.0;
   for(int k = 0; k < n; k++)
     {
      string s = part[k];
      StringTrimLeft(s);
      int eq = StringFind(s, "=");
      if(eq != 3 || StringLen(s) < 5)
         return false;
      double x = StringToDouble(StringSubstr(s, 4));
      if(x < -5.0 || x > 30.0)
         return false;
      if(StringSubstr(s, 0, 3) == "USD")
         usd = x;
      for(int i = 0; i < MC_N; i++)
         if(StringSubstr(s, 0, 3) == MacroCurrency(i))
            rate[i] = x;
     }
   for(int i = 0; i < MC_N; i++)
     {
      if(rate[i] < -100.0 || usd < -100.0)
         return false;
      g_diff[i] = (rate[i] - usd) / 100.0;
     }
   return true;
  }

long RatesAgeDays()
  {
   long y = StringToInteger(StringSubstr(InpRatesChecked, 0, 4));
   long m = StringToInteger(StringSubstr(InpRatesChecked, 5, 2));
   long d = StringToInteger(StringSubstr(InpRatesChecked, 8, 2));
   if(y < 2020 || m < 1 || m > 12 || d < 1)
      return 9999;
   return (long)TimeTradeServer() / 86400 - GuardDaysTo(y, m, d);
  }

//+------------------------------------------------------------------+
//| Deciding                                                         |
//+------------------------------------------------------------------+
// Closed daily bars of all seven pairs on the days of the first one, priced in dollars.
bool LoadDays(MacroDay &day[])
  {
   ArrayResize(day, 0);
   for(int i = 0; i < MC_N; i++)
     {
      MqlRates rate[];
      int n = CopyRates(g_symbol[i], PERIOD_D1, 1, BARS, rate);
      if(n < MC_LEAST + 30)
        {
         g_problem = StringFormat("loading the daily history of %s (%d of %d bars)", g_symbol[i], MathMax(n, 0), MC_LEAST + 30);
         return false;
        }
      if(i == 0)
         for(int k = 0; k < n; k++)
           {
            int w = GuardWeekday((long)rate[k].time / 86400);
            if(w == 0 || w == 6)
               continue;                                   // some brokers add a tiny Sunday bar
            int size = ArraySize(day);
            ArrayResize(day, size + 1, BARS);
            day[size].time = (long)rate[k].time / 86400 * 86400;
           }
      int at = 0;
      double close = 0.0;
      int missing = 0;
      for(int k = 0; k < ArraySize(day); k++)
        {
         while(at < n && (long)rate[at].time / 86400 * 86400 < day[k].time)
           {
            close = rate[at].close;
            at++;
           }
         bool there = at < n && (long)rate[at].time / 86400 * 86400 == day[k].time;
         double open = there ? rate[at].open : close;
         if(there)
            close = rate[at].close;
         else
            missing++;
         day[k].o[i] = open > 0.0 && g_dollarFirst[i] ? 1.0 / open : open;
         day[k].c[i] = close > 0.0 && g_dollarFirst[i] ? 1.0 / close : close;
         if(!there && k == ArraySize(day) - 1)
           {
            g_problem = StringFormat("waiting for yesterday's bar of %s", g_symbol[i]);
            return false;
           }
        }
      if(missing > 60)
        {
         g_problem = StringFormat("the daily history of %s has holes", g_symbol[i]);
         return false;
        }
     }
   // Drop the first days in which a pair had no price yet.
   int first = 0, size = ArraySize(day);
   for(int k = 0; k < size; k++)
      for(int i = 0; i < MC_N; i++)
         if(day[k].c[i] <= 0.0 || day[k].o[i] <= 0.0)
            first = k + 1;
   for(int k = first; k < size; k++)
      day[k - first] = day[k];
   ArrayResize(day, size - first);
   return true;
  }

bool Decide()
  {
   long today = (long)TimeTradeServer() / 86400 * 86400;
   MacroDay day[];
   if(!LoadDays(day))
      return false;
   long closed = day[ArraySize(day) - 1].time;
   if(closed >= today || today - closed > 5 * 86400)
     {
      g_problem = "the newest daily bar is not yesterday's";
      return false;
     }
   MacroPlan plan;
   if(!MacroDecide(day, g_diff, MacroMonth(today), plan))
     {
      g_problem = "the price history is too short or damaged";
      return false;
     }
   bool started = g_planDay > 0;
   bool turned = started && plan.fear != g_plan.fear;
   bool month = started && MacroMonth(today) != MacroMonth(closed);
   g_plan = plan;
   g_planDay = today;
   g_problem = "";
   if(!started || turned || month)
      Notify("plan", Opinion(), 5);
   return true;
  }

string Arrow(double x)
  {
   return x > 1e-9 ? "+" : x < -1e-9 ? "-" : " ";
  }

string Opinion()
  {
   string text = "What the brains want (+ buy, - sell the currency):";
   for(int b = 0; b < MC_BRAINS; b++)
     {
      text += StringFormat("\n%s (%.0f%%):", MacroBrain(b), 100.0 * g_plan.share[b]);
      for(int i = 0; i < MC_N; i++)
         if(MathAbs(g_plan.view[b * MC_N + i]) > 1e-9)
            text += " " + Arrow(g_plan.view[b * MC_N + i]) + MacroCurrency(i);
     }
   text += g_plan.fear ? "\nMarket: nervous, the carry brain stands aside" : "\nMarket: normal";
   return text;
  }

//+------------------------------------------------------------------+
//| Trading                                                          |
//+------------------------------------------------------------------+
// Wanted lots of the pair, positive = buy the pair, not yet rounded.
double WantedLots(int i)
  {
   double gross = 0.0;
   for(int k = 0; k < MC_N; k++)
      gross += MathAbs(g_plan.w[k]) * InpScale;
   double shrink = gross > MAX_LEVERAGE ? MAX_LEVERAGE / gross : 1.0;
   double bid = SymbolInfoDouble(g_symbol[i], SYMBOL_BID);
   double contract = SymbolInfoDouble(g_symbol[i], SYMBOL_TRADE_CONTRACT_SIZE);
   if(bid <= 0.0 || contract <= 0.0)
      return 0.0;
   double dollars = g_plan.w[i] * InpScale * shrink * MathMin(AccountInfoDouble(ACCOUNT_EQUITY), AccountInfoDouble(ACCOUNT_BALANCE));
   return g_dollarFirst[i] ? -dollars / contract : dollars / (bid * contract);
  }

// An emergency stop was hit since the month began: leave this pair alone until the next one.
bool StoppedThisMonth(const string symbol)
  {
   long now = (long)TimeTradeServer();
   long from = now;
   while(MacroMonth(from - 86400) == MacroMonth(now))
      from -= 86400;
   if(!HistorySelect((datetime)(from / 86400 * 86400), (datetime)(now + 86400)))
      return true;
   for(int k = HistoryDealsTotal() - 1; k >= 0; k--)
     {
      ulong deal = HistoryDealGetTicket(k);
      if(deal != 0 && HistoryDealGetString(deal, DEAL_SYMBOL) == symbol
         && HistoryDealGetInteger(deal, DEAL_REASON) == DEAL_REASON_SL
         && HistoryDealGetInteger(deal, DEAL_TIME) >= from / 86400 * 86400)
         return true;
     }
   return false;
  }

bool Done(bool ok, const string what)
  {
   g_nextOrder = GetTickCount64() + 3000;             // wait until the terminal shows the result
   uint code = trade.ResultRetcode();
   if(ok && (code == TRADE_RETCODE_DONE || code == TRADE_RETCODE_DONE_PARTIAL || code == TRADE_RETCODE_PLACED))
     {
      Notify("did" + what + IntegerToString((long)GetTickCount64()), what, 0);
      return true;
     }
   g_nextOrder = GetTickCount64() + 600000;
   Notify("refused" + what, StringFormat("%s was refused by the broker (%s). I try again later.", what, trade.ResultRetcodeDescription()), 3600);
   return false;
  }

// Brings one pair to the wanted size with at most one order. True when an order was sent.
bool Adjust(int i, double want)
  {
   string symbol = g_symbol[i];
   double step = SymbolInfoDouble(symbol, SYMBOL_VOLUME_STEP), least = SymbolInfoDouble(symbol, SYMBOL_VOLUME_MIN);
   double held = 0.0, volume = 0.0;
   ulong ticket = 0;
   for(int k = 0; k < PositionsTotal(); k++)
     {
      ulong t = PositionGetTicket(k);
      if(t == 0 || PositionGetString(POSITION_SYMBOL) != symbol || PositionGetInteger(POSITION_MAGIC) != InpMagic)
         continue;
      double v = PositionGetDouble(POSITION_VOLUME);
      bool buy = PositionGetInteger(POSITION_TYPE) == POSITION_TYPE_BUY;
      if((buy && want <= 0.0) || (!buy && want >= 0.0))     // wrong side, or not wanted any more
        {
         trade.SetTypeFillingBySymbol(symbol);
         Done(trade.PositionClose(t), StringFormat("Closed %s %.2f lots", symbol, v));
         return true;
        }
      held += v;
      ticket = t;
      volume = v;
     }
   double size = MathAbs(want);
   double off = size - held;
   if(MathAbs(off) < 0.75 * step || MathAbs(off) < 0.15 * size)
      return false;                                         // close enough, save the costs
   double lots = MathRound(MathRound(MathAbs(off) / step) * step * 1e8) / 1e8;
   if(lots < least - 1e-9)
      return false;
   trade.SetTypeFillingBySymbol(symbol);
   if(off < 0.0)
     {
      if(lots > volume - least + 1e-9)
         Done(trade.PositionClose(ticket), StringFormat("Closed %s %.2f lots", symbol, volume));
      else
         Done(trade.PositionClosePartial(ticket, lots), StringFormat("Reduced %s by %.2f lots", symbol, lots));
      return true;
     }
   if(StoppedThisMonth(symbol))
      return false;
   int dir = want > 0.0 ? 1 : -1;
   double price = SymbolInfoDouble(symbol, dir > 0 ? SYMBOL_ASK : SYMBOL_BID);
   double distance = price * MathMin(0.25, MathMax(0.03, STOP_DAYS * g_plan.vol[i]));
   double sl = NormalizeDouble(price - dir * distance, (int)SymbolInfoInteger(symbol, SYMBOL_DIGITS));
   string what = StringFormat("%s %s %.2f lots, emergency stop %s", dir > 0 ? "BUY" : "SELL", symbol, lots,
                              DoubleToString(sl, (int)SymbolInfoInteger(symbol, SYMBOL_DIGITS)));
   Done(dir > 0 ? trade.Buy(lots, symbol, 0.0, sl, 0.0, "APEX Macro") : trade.Sell(lots, symbol, 0.0, sl, 0.0, "APEX Macro"), what);
   return true;
  }

// The cheap hours: London and the New York morning. Around 17:00 New York spreads are five times wider.
bool CheapHour()
  {
   long ny = NewYorkNow();
   int day = GuardWeekday(ny / 86400), hour = (int)(ny % 86400 / 3600);
   return day >= 1 && day <= 5 && hour >= 3 && hour < 11;
  }

bool CloseAll()
  {
   for(int k = PositionsTotal() - 1; k >= 0; k--)
     {
      ulong t = PositionGetTicket(k);
      if(t == 0 || PositionGetInteger(POSITION_MAGIC) != InpMagic)
         continue;
      string symbol = PositionGetString(POSITION_SYMBOL);
      trade.SetTypeFillingBySymbol(symbol);
      Done(trade.PositionClose(t), "Closed " + symbol);
      return false;
     }
   return true;
  }

// True when the account has fallen too far from its highest value. Remembered across restarts.
bool Halted()
  {
   double equity = AccountInfoDouble(ACCOUNT_EQUITY);
   if(equity <= 0.0)
      return true;
   if(!GlobalVariableCheck(Key("TOP")) || equity > GlobalVariableGet(Key("TOP")))
      GlobalVariableSet(Key("TOP"), equity);
   if(!GlobalVariableCheck(Key("HALT")) && equity <= GlobalVariableGet(Key("TOP")) * (1.0 - InpMaxFallPercent / 100.0))
     {
      GlobalVariableSet(Key("HALT"), 1.0);
      GlobalVariablesFlush();
      Notify("halt", StringFormat("STOP. The account fell %.1f%% from its top. I close everything and do not trade any more.", InpMaxFallPercent), 5);
     }
   return GlobalVariableCheck(Key("HALT"));
  }

// How far the account already is below its highest balance, in percent.
double AlreadyLost()
  {
   if(!HistorySelect(0, TimeTradeServer() + 86400))
      return 100.0;
   double balance = 0.0, top = 0.0;
   int total = HistoryDealsTotal();
   for(int k = 0; k < total; k++)
     {
      ulong deal = HistoryDealGetTicket(k);
      if(deal == 0)
         continue;
      balance += HistoryDealGetDouble(deal, DEAL_PROFIT) + HistoryDealGetDouble(deal, DEAL_SWAP)
                 + HistoryDealGetDouble(deal, DEAL_COMMISSION) + HistoryDealGetDouble(deal, DEAL_FEE);
      top = MathMax(top, balance);
     }
   return top > 0.0 ? 100.0 * (1.0 - AccountInfoDouble(ACCOUNT_EQUITY) / top) : 100.0;
  }

string Results()
  {
   double start = GlobalVariableGet(Key("START"));
   double days = ((double)(long)TimeTradeServer() - GlobalVariableGet(Key("SINCE"))) / 86400.0;
   double gain = AccountInfoDouble(ACCOUNT_EQUITY) - start;
   return StringFormat("Result after %.0f days: %s (%+.2f%%)\n%s", days, Money(gain), start > 0.0 ? 100.0 * gain / start : 0.0,
                       days < 1095.0 ? "Too early to prove anything: a strategy like this needs years." : "Show this to Claude for a proper test.");
  }

void ShowPanel(const string state)
  {
   string text = "APEX MACRO on account " + IntegerToString(AccountInfoInteger(ACCOUNT_LOGIN)) + "\n\n" + state;
   if(g_planDay > 0)
     {
      text += "\n\n" + Opinion() + "\n\nWanted size:";
      for(int i = 0; i < MC_N; i++)
         text += StringFormat("\n%s %+.3f lots", g_symbol[i], WantedLots(i));
     }
   text += "\n\n" + Results();
   if(RatesAgeDays() > 60)
      text += "\n\nPLEASE CHECK THE CENTRAL BANK RATES in the settings. They are older than two months.";
   Comment(text);
  }

int OnInit()
  {
   g_fileTag = "m";
   g_speaker = "MACRO";
   long login = AccountInfoInteger(ACCOUNT_LOGIN);
   string why = "";
   if(InpAccount != login)
      why = StringFormat("type the number of your DEMO account in InpAccount. This account is %I64d.", login);
   else if(AccountInfoInteger(ACCOUNT_TRADE_MODE) != ACCOUNT_TRADE_MODE_DEMO)
      why = "this is not a demo account.";
   else if(GlobalVariableCheck(StringFormat("RG%I64d_REMAINING", login)))
      why = "RiskGuard watches this account. Use another demo account for ApexMacro.";
   else if(AccountInfoInteger(ACCOUNT_MARGIN_MODE) != ACCOUNT_MARGIN_MODE_RETAIL_HEDGING)
      why = "open the demo account with the hedging option.";
   else if(AccountInfoString(ACCOUNT_CURRENCY) != "USD")
      why = "open the demo account in dollars.";
   else if(!GlobalVariableCheck(Key("START")) && AlreadyLost() > 2.0)
      why = "this account has already lost money. Start with a fresh demo account.";
   else if(!ReadRates())
      why = "InpRates is not written correctly.";
   else if(InpScale <= 0.0 || InpScale > 3.0 || InpMaxFallPercent < 1.0 || InpMaxFallPercent > 30.0)
      why = "InpScale must be up to 3 and InpMaxFallPercent between 1 and 30.";
   for(int i = 0; i < MC_N && why == ""; i++)
     {
      string cur = MacroCurrency(i);
      g_dollarFirst[i] = i >= 4;
      g_symbol[i] = FindSymbol(g_dollarFirst[i] ? "USD" + cur : cur + "USD");
      if(g_symbol[i] == "")
         why = "this broker has no pair for " + cur + ".";
     }
   if(why != "")
     {
      Alert("ApexMacro: ", why);
      return INIT_PARAMETERS_INCORRECT;
     }
   if(InpStartAgain)
     {
      GlobalVariableDel(Key("HALT"));
      GlobalVariableDel(Key("TOP"));
     }
   if(!GlobalVariableCheck(Key("START")))
     {
      GlobalVariableSet(Key("START"), AccountInfoDouble(ACCOUNT_EQUITY));
      GlobalVariableSet(Key("SINCE"), (double)(long)TimeTradeServer());
     }
   g_planDay = 0;
   trade.SetExpertMagicNumber((ulong)InpMagic);
   trade.SetDeviationInPoints(30);
   FolderCreate("RiskGuard");
   FolderCreate("RiskGuard\\out");
   return EventSetTimer(1) ? INIT_SUCCEEDED : INIT_FAILED;
  }

void OnDeinit(const int reason)
  {
   EventKillTimer();
   Comment("");
  }

ulong g_nextTry = 0;

void OnTimer()
  {
   if(!TerminalInfoInteger(TERMINAL_CONNECTED) || TimeTradeServer() == 0)
      return;
   string state = Step();
   if(GetTickCount64() - g_lastPanel >= 10000)
     {
      g_lastPanel = GetTickCount64();
      ShowPanel(state);
     }
  }

string Step()
  {
   if(!TerminalInfoInteger(TERMINAL_TRADE_ALLOWED) || !MQLInfoInteger(MQL_TRADE_ALLOWED))
      return "STOPPED: Algo Trading is off";
   ulong now = GetTickCount64();
   if(Halted())
     {
      if(now >= g_nextOrder)
         CloseAll();
      return "STOPPED FOR GOOD: the account fell too far from its top";
     }
   if(!CheapHour())
      return "Waiting for the cheap hours (3:00 to 11:00 in New York)";
   long today = (long)TimeTradeServer() / 86400 * 86400;
   if(g_planDay != today)
     {
      if(now < g_nextTry)
         return "Waiting: " + g_problem;
      g_nextTry = now + 30000;
      if(!Decide())
        {
         Notify("problem" + g_problem, "Not trading: " + g_problem + ".", 86400);
         return "Waiting: " + g_problem;
        }
      if(RatesAgeDays() > 60)
         Notify("rates", "Please check the central bank rates in the settings of ApexMacro. They are older than two months.", 604800);
     }
   if(now < g_nextOrder)
      return "Trading";
   for(int i = 0; i < MC_N; i++)
     {
      double ask = SymbolInfoDouble(g_symbol[i], SYMBOL_ASK), bid = SymbolInfoDouble(g_symbol[i], SYMBOL_BID);
      if(bid <= 0.0 || ask < bid || ask - bid > 0.0005 * bid)
         continue;                                          // too expensive right now
      if(Adjust(i, WantedLots(i)))
         return "Trading";
     }
   return "All positions are as wanted";
  }
