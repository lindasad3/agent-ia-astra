//+------------------------------------------------------------------+
//| ApexAgent.mq5 - trades by itself, on a DEMO account.             |
//| It learns from past bars at every start and after every new one. |
//| RiskGuard must run on another chart: it alone decides how much   |
//| may be risked. Without it, the agent opens nothing.              |
//+------------------------------------------------------------------+
#property copyright "APEX"
#property version   "1.00"
#property description "Self-learning trading agent for a demo account. Needs RiskGuard on another chart."

#include <Trade\Trade.mqh>
#include "GuardCore.mqh"
#include "GuardTime.mqh"
#include "GuardFiles.mqh"
#include "AgentCore.mqh"

enum ENUM_AGENT_MODE
  {
   AGENT_LEARN = 0,       // Learn: trade the brains that do best at the moment
   AGENT_PROOF = 1        // Proof: trade only what has statistical proof (rare)
  };

input long   InpAccount          = 0;                 // Number of the DEMO account it may trade on
input ENUM_AGENT_MODE InpMode    = AGENT_LEARN;       // How strict it is
input string InpSymbols          = "EURUSD,GBPUSD,USDJPY,XAUUSD";  // Markets, separated by commas (at most 8)
input double InpCommissionPerLot = 7.0;               // Commission per lot, open and close together
input int    InpHistoryBars      = 20000;             // One-hour bars to learn from at the start
input int    InpNewsMinutes      = 45;                // No new trade this long before or after big news (0 = off)
input long   InpMagic            = 260829;            // Marks the agent's own trades

// The agent is unproven. It never trades an account with less room than this, whatever the settings.
#define LEAST_ROOM 500.0

struct AgentMarket
  {
   string            name;
   AgentBar          bar[];
   long              last;          // server time of the newest bar
   bool              ready;
   int               seen;          // bars received while the history loads
   int               waits;
   AgentChoice       wish;          // what the council wants now
   long              wishUntil;     // server time
  };

CTrade      trade;
AgentMarket g_market[AG_SYMBOLS];
int         g_markets = 0;
bool        g_trained = false;
string      g_noteKey[];
ulong       g_noteAt[];
ulong       g_nextOrder = 0;
long        g_reportDay = 0;
string      g_lastAction = "nothing yet";

string Key(const string name)
  {
   return StringFormat("RG%I64d_%s", AccountInfoInteger(ACCOUNT_LOGIN), name);
  }

double Published(const string name)
  {
   return GlobalVariableCheck(Key(name)) ? GlobalVariableGet(Key(name)) : 0.0;
  }

string Money(double x)
  {
   return x < 0.0 ? StringFormat("-$%.2f", -x) : StringFormat("$%.2f", x);
  }

void Notify(const string key, const string text, int quietSeconds)
  {
   ulong now = GetTickCount64();
   int n = ArraySize(g_noteKey), at = -1;
   for(int i = 0; i < n; i++)
      if(g_noteKey[i] == key)
         at = i;
   if(at >= 0 && now - g_noteAt[at] < (ulong)quietSeconds * 1000)
      return;
   if(at < 0)
     {
      ArrayResize(g_noteKey, n + 1);
      ArrayResize(g_noteAt, n + 1);
      at = n;
      g_noteKey[at] = key;
     }
   g_noteAt[at] = now;
   Print("ApexAgent: ", text);
   PutMessage(DIR_OUT, "AGENT. " + text);
  }

//+------------------------------------------------------------------+
//| Learning                                                         |
//+------------------------------------------------------------------+
double CommissionInPrice(const string symbol, double price)
  {
   double profit = 0.0;
   if(price <= 0.0 || !OrderCalcProfit(ORDER_TYPE_BUY, symbol, 1.0, price, price * 1.001, profit) || profit <= 0.0)
      return 0.0;
   return InpCommissionPerLot * price * 0.001 / profit;
  }

void AddBar(int m, const MqlRates &rate, long shift)
  {
   int n = ArraySize(g_market[m].bar);
   ArrayResize(g_market[m].bar, n + 1, 5000);
   g_market[m].bar[n].ny = (long)rate.time - shift;
   g_market[m].bar[n].o = rate.open;
   g_market[m].bar[n].h = rate.high;
   g_market[m].bar[n].l = rate.low;
   g_market[m].bar[n].c = rate.close;
   g_market[m].bar[n].spread = rate.spread * SymbolInfoDouble(g_market[m].name, SYMBOL_POINT);
   if(rate.spread <= 0)
      g_market[m].bar[n].spread = MathMax(0.0, SymbolInfoDouble(g_market[m].name, SYMBOL_ASK) - SymbolInfoDouble(g_market[m].name, SYMBOL_BID));
   g_market[m].last = (long)rate.time;
  }

// The terminal downloads old bars in the background. Wait until their number stops growing.
bool LoadHistory()
  {
   bool all = true;
   for(int m = 0; m < g_markets; m++)
     {
      if(g_market[m].ready)
         continue;
      MqlRates rate[];
      int n = CopyRates(g_market[m].name, PERIOD_H1, 1, InpHistoryBars, rate);
      if(n > g_market[m].seen)
        {
         g_market[m].seen = n;
         g_market[m].waits = 0;
        }
      g_market[m].waits++;
      if(n < 1000 || (n < InpHistoryBars && g_market[m].waits < 15))
        {
         all = false;
         if(g_market[m].waits > 120)
            Notify("history" + g_market[m].name, StringFormat("Waiting for the price history of %s. Open a one-hour chart of it once.", g_market[m].name), 3600);
         continue;
        }
      long shift = ServerMinusNewYork();
      ArrayResize(g_market[m].bar, 0);
      for(int i = 0; i < n; i++)
         AddBar(m, rate[i], shift);
      g_market[m].ready = true;
     }
   return all;
  }

void Train()
  {
   AgentReset();
   int at[AG_SYMBOLS];
   double commission[AG_SYMBOLS];
   for(int m = 0; m < g_markets; m++)
     {
      at[m] = 0;
      commission[m] = CommissionInPrice(g_market[m].name, g_market[m].bar[ArraySize(g_market[m].bar) - 1].c);
     }
   while(true)
     {
      int next = -1;                                        // the oldest bar of all markets
      for(int m = 0; m < g_markets; m++)
         if(at[m] < ArraySize(g_market[m].bar)
            && (next < 0 || g_market[m].bar[at[m]].ny < g_market[next].bar[at[next]].ny))
            next = m;
      if(next < 0)
         break;
      AgentChoice ignored;
      AgentOnBar(next, g_market[next].bar, at[next], commission[next], true, false, ignored);
      at[next]++;
     }
   int lessons = 0;
   for(int b = 0; b < AG_BRAINS; b++)
      lessons += ag_count[b];
   g_trained = true;
   Notify("trained", StringFormat("Ready. Learned from %d paper trades on %d markets.\n%s", lessons, g_markets, League()), 5);
  }

// Recent form of a brain over all moods, in R per trade.
double Form(int brain)
  {
   double sum = 0.0, weight = AG_PRIOR;
   for(int mood = 0; mood < AG_MOODS; mood++)
     {
      sum += ag_pool[brain][mood].mean * ag_pool[brain][mood].weight;
      weight += ag_pool[brain][mood].weight;
     }
   return sum / weight;
  }

string League()
  {
   bool used[AG_BRAINS];
   for(int b = 0; b < AG_BRAINS; b++)
      used[b] = false;
   string text = "Brains, recent form on paper (R per trade):";
   for(int place = 0; place < AG_BRAINS; place++)
     {
      int best = -1;
      for(int b = 0; b < AG_BRAINS; b++)
         if(!used[b] && (best < 0 || Form(b) > Form(best)))
            best = b;
      used[best] = true;
      text += StringFormat("\n%d. %s %+.2f", place + 1, AgentBrainName(best), Form(best));
     }
   return text;
  }

//+------------------------------------------------------------------+
//| What its real trades on this account say                         |
//+------------------------------------------------------------------+
string Results()
  {
   if(!HistorySelect(0, TimeTradeServer() + 86400))
      return "Results: history not available.";
   long id[];
   double net[], entered[], left[];
   int total = HistoryDealsTotal();
   for(int i = 0; i < total; i++)
     {
      ulong deal = HistoryDealGetTicket(i);
      if(deal == 0)
         continue;
      long position = HistoryDealGetInteger(deal, DEAL_POSITION_ID);
      bool entry = HistoryDealGetInteger(deal, DEAL_ENTRY) == DEAL_ENTRY_IN;
      int n = ArraySize(id), at = -1;
      for(int k = n - 1; k >= 0 && at < 0; k--)
         if(id[k] == position)
            at = k;
      if(at < 0)
        {
         // Only the opening deal shows whose trade it is; RiskGuard may have closed it.
         if(!entry || HistoryDealGetInteger(deal, DEAL_MAGIC) != InpMagic)
            continue;
         at = n;
         ArrayResize(id, n + 1);
         ArrayResize(net, n + 1);
         ArrayResize(entered, n + 1);
         ArrayResize(left, n + 1);
         id[at] = position;
         net[at] = 0.0;
         entered[at] = 0.0;
         left[at] = 0.0;
        }
      net[at] += HistoryDealGetDouble(deal, DEAL_PROFIT) + HistoryDealGetDouble(deal, DEAL_SWAP)
                 + HistoryDealGetDouble(deal, DEAL_COMMISSION) + HistoryDealGetDouble(deal, DEAL_FEE);
      if(entry)
         entered[at] += HistoryDealGetDouble(deal, DEAL_VOLUME);
      else
         left[at] += HistoryDealGetDouble(deal, DEAL_VOLUME);
     }
   int n = 0, wins = 0;
   double sum = 0.0, square = 0.0;
   for(int k = 0; k < ArraySize(id); k++)
      if(left[k] >= entered[k] - 1e-6)
        {
         n++;
         sum += net[k];
         square += net[k] * net[k];
         if(net[k] > 0.0)
            wins++;
        }
   if(n == 0)
      return "Results: no finished trade yet.";
   double mean = sum / n;
   double deviation = MathSqrt(MathMax(0.0, square / n - mean * mean));
   double t = deviation > 0.0 ? mean / deviation * MathSqrt((double)n) : 0.0;
   string verdict = "too early to say, it takes at least 200 trades";
   if(n >= 200)
      verdict = t > 2.0 ? "good signs, show them to Claude" : t < -2.0 ? "it loses, do not use it on a real account" : "no proof that it wins";
   return StringFormat("Results: %d trades, %d won, %s in total, %s per trade. Verdict: %s.", n, wins, Money(sum), Money(mean), verdict);
  }

//+------------------------------------------------------------------+
//| Trading                                                          |
//+------------------------------------------------------------------+
bool Holding(const string symbol)
  {
   for(int i = 0; i < PositionsTotal(); i++)
      if(PositionGetTicket(i) != 0 && PositionGetString(POSITION_SYMBOL) == symbol)
         return true;
   return false;
  }

bool BigNews(const string symbol)
  {
   if(InpNewsMinutes <= 0)
      return false;
   string currency[2];
   currency[0] = SymbolInfoString(symbol, SYMBOL_CURRENCY_BASE);
   currency[1] = SymbolInfoString(symbol, SYMBOL_CURRENCY_PROFIT);
   datetime now = TimeTradeServer();
   for(int k = 0; k < 2; k++)
     {
      MqlCalendarValue value[];
      CalendarValueHistory(value, now - InpNewsMinutes * 60, now + InpNewsMinutes * 60, NULL, currency[k]);
      for(int i = 0; i < ArraySize(value); i++)
        {
         MqlCalendarEvent event;
         if(CalendarEventById(value[i].event_id, event) && event.importance == CALENDAR_IMPORTANCE_HIGH)
            return true;
        }
     }
   return false;
  }

// Why it may not open anything now, or "".
string Obstacle()
  {
   double age = (double)(long)TimeLocal() - (GlobalVariableCheck("RG_HEARTBEAT") ? GlobalVariableGet("RG_HEARTBEAT") : 0.0);
   if(age > 10.0)
      return "RiskGuard is not running";
   if(Published("REMAINING") < LEAST_ROOM)
      return StringFormat("the account has %s of drawdown left, the agent needs %s", Money(Published("REMAINING")), Money(LEAST_ROOM));
   if(!TerminalInfoInteger(TERMINAL_TRADE_ALLOWED) || !MQLInfoInteger(MQL_TRADE_ALLOWED))
      return "Algo Trading is off";
   return "";
  }

void TryOpen(int m)
  {
   AgentChoice w = g_market[m].wish;
   string symbol = g_market[m].name;
   if((long)TimeTradeServer() > g_market[m].wishUntil)
     {
      g_market[m].wish.brain = -1;
      return;
     }
   if(GetTickCount64() < g_nextOrder)
      return;
   if(Holding(symbol))
     {
      g_market[m].wish.brain = -1;
      return;
     }
   string why = Obstacle();
   if(why != "")
     {
      Notify("obstacle" + why, "I see a trade but may not open it: " + why + ".", 14400);
      return;
     }
   double budget = Published("BUDGET");
   if(budget <= 0.0)
      return;                                               // RiskGuard says no, or is busy: ask again in a second
   if(BigNews(symbol))
     {
      Notify("news" + symbol, symbol + ": big news is close, I let this one go.", 3600);
      g_market[m].wish.brain = -1;
      return;
     }
   double ask = SymbolInfoDouble(symbol, SYMBOL_ASK), bid = SymbolInfoDouble(symbol, SYMBOL_BID);
   double spread = ask - bid, point = SymbolInfoDouble(symbol, SYMBOL_POINT);
   int digits = (int)SymbolInfoInteger(symbol, SYMBOL_DIGITS);
   if(bid <= 0.0 || spread < 0.0 || spread * 5.0 > w.distance
      || w.distance <= SymbolInfoInteger(symbol, SYMBOL_TRADE_STOPS_LEVEL) * point + spread)
      return;                                               // too expensive right now
   double price = w.dir > 0 ? ask : bid;
   double sl = NormalizeDouble(price - w.dir * w.distance, digits);
   double tp = NormalizeDouble(price + w.dir * w.distance * AG_TARGET_R, digits);
   double profit = 0.0;
   // The same sum as RiskGuard: distance to the stop, one spread of slippage, commission.
   if(!OrderCalcProfit(w.dir > 0 ? ORDER_TYPE_BUY : ORDER_TYPE_SELL, symbol, 1.0, price, sl - w.dir * spread, profit) || profit >= 0.0)
      return;
   double perLot = InpCommissionPerLot - profit;
   double lots = GuardLots(0.97 * budget * w.confidence, perLot, SymbolInfoDouble(symbol, SYMBOL_VOLUME_STEP),
                           SymbolInfoDouble(symbol, SYMBOL_VOLUME_MIN), SymbolInfoDouble(symbol, SYMBOL_VOLUME_MAX));
   g_market[m].wish.brain = -1;                             // one attempt, never a double order
   if(lots <= 0.0)
     {
      Notify("small" + symbol, StringFormat("%s: even the smallest lot risks more than %s, I let this one go.", symbol, Money(budget * w.confidence)), 14400);
      return;
     }
   g_nextOrder = GetTickCount64() + 3000;                   // RiskGuard first has to count this trade
   trade.SetTypeFillingBySymbol(symbol);
   string note = "APEX " + AgentBrainName(w.brain);
   bool ok = w.dir > 0 ? trade.Buy(lots, symbol, 0.0, sl, tp, note) : trade.Sell(lots, symbol, 0.0, sl, tp, note);
   uint code = trade.ResultRetcode();
   string what = StringFormat("%s %s %.2f lots", w.dir > 0 ? "BUY" : "SELL", symbol, lots);
   if(!ok || (code != TRADE_RETCODE_DONE && code != TRADE_RETCODE_DONE_PARTIAL && code != TRADE_RETCODE_PLACED))
     {
      Notify("refused" + symbol, StringFormat("%s was refused by the broker (%s).", what, trade.ResultRetcodeDescription()), 60);
      return;
     }
   g_lastAction = what + ", " + AgentBrainName(w.brain);
   Notify("open" + symbol + IntegerToString((long)GetTickCount64()),
          StringFormat("%s\nEntry about %s, stop %s, target %s\nPlanned risk %s\nBrain: %s\nMarket: %s\nExpected from recent form: %+.2f R%s", what,
                       DoubleToString(price, digits), DoubleToString(sl, digits), DoubleToString(tp, digits), Money(lots * perLot),
                       AgentBrainName(w.brain), AgentMoodName(w.mood), w.score, w.proven ? " (proven)" : " (not proven)"), 0);
  }

// Leave after two days or before the weekend, exactly as on paper.
void CloseOld()
  {
   long ny = NewYorkNow(), shift = ServerMinusNewYork();
   for(int i = PositionsTotal() - 1; i >= 0; i--)
     {
      ulong ticket = PositionGetTicket(i);
      if(ticket == 0 || PositionGetInteger(POSITION_MAGIC) != InpMagic)
         continue;
      string symbol = PositionGetString(POSITION_SYMBOL);
      long opened = PositionGetInteger(POSITION_TIME) - shift;
      int bars = 0;
      for(int m = 0; m < g_markets; m++)
         if(g_market[m].name == symbol)
            for(int k = ArraySize(g_market[m].bar) - 1; k >= 0 && g_market[m].bar[k].ny + 3600 > opened; k--)
               bars++;
      if(!AgentMustLeave(ny, bars) || GetTickCount64() < g_nextOrder)
         continue;
      g_nextOrder = GetTickCount64() + 3000;
      if(!trade.PositionClose(ticket))
         Notify("close" + IntegerToString((long)ticket), StringFormat("PROBLEM. I could not close %s (%s). Still trying.", symbol, trade.ResultRetcodeDescription()), 300);
     }
  }

void NewBars(int m)
  {
   MqlRates rate[];
   int n = CopyRates(g_market[m].name, PERIOD_H1, 1, 100, rate);
   if(n <= 0 || (long)rate[n - 1].time <= g_market[m].last)
      return;
   long shift = ServerMinusNewYork();
   for(int i = 0; i < n; i++)
     {
      if((long)rate[i].time <= g_market[m].last)
         continue;
      AddBar(m, rate[i], shift);
      int t = ArraySize(g_market[m].bar) - 1;
      AgentChoice choice;
      AgentOnBar(m, g_market[m].bar, t, CommissionInPrice(g_market[m].name, rate[i].close), !Holding(g_market[m].name),
                 InpMode == AGENT_PROOF, choice);
      g_market[m].wish = choice;
      g_market[m].wishUntil = (long)rate[i].time + 3600 + 180;     // an old idea is not traded
     }
  }

void ShowPanel()
  {
   string why = Obstacle();
   Comment("APEX AGENT on account ", AccountInfoInteger(ACCOUNT_LOGIN), "\n\n",
           InpMode == AGENT_LEARN ? "Mode: LEARN" : "Mode: PROOF", "\n",
           why == "" ? (Published("BUDGET") > 0.0 ? "Waiting for a trade. RiskGuard allows " + Money(Published("BUDGET")) : "RiskGuard allows no new trade now")
           : "STOPPED: " + why, "\nLast trade: ", g_lastAction, "\n\n", League(), "\n\n", Results());
  }

string FindSymbol(const string wanted)
  {
   string w = wanted;
   StringTrimLeft(w);
   StringTrimRight(w);
   StringToUpper(w);
   if(w == "")
      return "";
   for(int i = 0; i < SymbolsTotal(false); i++)
     {
      string name = SymbolName(i, false), upper = name;
      StringToUpper(upper);
      if(StringFind(upper, w) == 0 && SymbolSelect(name, true))
         return name;
     }
   return "";
  }

int OnInit()
  {
   g_fileTag = "a";
   if(InpAccount != AccountInfoInteger(ACCOUNT_LOGIN))
     {
      Alert("ApexAgent: type the number of your DEMO account in InpAccount. This account is ", AccountInfoInteger(ACCOUNT_LOGIN), ".");
      return INIT_PARAMETERS_INCORRECT;
     }
   string wanted[];
   int n = StringSplit(InpSymbols, ',', wanted);
   g_markets = 0;
   for(int i = 0; i < n && g_markets < AG_SYMBOLS; i++)
     {
      string name = FindSymbol(wanted[i]);
      if(name == "")
        {
         Print("ApexAgent: this broker has no ", wanted[i]);
         continue;
        }
      g_market[g_markets].name = name;
      g_market[g_markets].ready = false;
      g_market[g_markets].seen = 0;
      g_market[g_markets].waits = 0;
      g_market[g_markets].last = 0;
      g_market[g_markets].wish.brain = -1;
      g_market[g_markets].wishUntil = 0;
      g_markets++;
     }
   if(g_markets == 0)
      return INIT_PARAMETERS_INCORRECT;
   g_trained = false;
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

ulong g_lastPanel = 0;

void OnTimer()
  {
   if(!TerminalInfoInteger(TERMINAL_CONNECTED) || TimeTradeServer() == 0)
      return;
   if(!g_trained)
     {
      if(!LoadHistory())
        {
         Comment("APEX AGENT\n\nLoading the price history...");
         return;
        }
      Train();
      g_reportDay = GuardTradingDay(NewYorkNow());
     }
   for(int m = 0; m < g_markets; m++)
      NewBars(m);
   CloseOld();
   for(int m = 0; m < g_markets; m++)
      if(g_market[m].wish.brain >= 0)
         TryOpen(m);
   long today = GuardTradingDay(NewYorkNow());
   if(today != g_reportDay)
     {
      g_reportDay = today;
      Notify("daily", "Daily report\n" + Results() + "\n" + League(), 5);
     }
   if(GetTickCount64() - g_lastPanel >= 10000)
     {
      g_lastPanel = GetTickCount64();
      ShowPanel();
     }
  }
