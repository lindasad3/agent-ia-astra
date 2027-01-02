//+------------------------------------------------------------------+
//| AgentCore.mqh - how the agent thinks, free of any MT5 call.      |
//| The same file runs in MT5 and in the replay of past years.       |
//|                                                                  |
//| Eight brains watch every market on one-hour bars. Each of them   |
//| trades on paper all the time. A memory keeps their results per   |
//| market and per market mood, and forgets old ones. The council    |
//| lets the brain speak that does best in the present mood.         |
//+------------------------------------------------------------------+
#ifndef AGENT_CORE
#define AGENT_CORE

#define AG_SYMBOLS 8
#define AG_BRAINS  8
#define AG_MOODS   4
#define AG_WARMUP  130               // bars needed before the first opinion

#define AG_STOP_ATR    1.5
#define AG_TARGET_R    2.0
#define AG_MAX_BARS    48
#define AG_HALF_LIFE   60.0          // after this many trades a result counts half
#define AG_PRIOR       30.0          // trades of doubt before a brain is believed
#define AG_SD          1.3           // typical spread of one result, in R
#define AG_PROOF       1.64          // standard errors above zero that count as proof

struct AgentBar
  {
   long              ny;            // New York time at the open of the bar, seconds
   double            o;             // bid prices
   double            h;
   double            l;
   double            c;
   double            spread;
  };

struct AgentView                    // what the brains see at the close of a bar
  {
   double            c;
   double            o;
   double            h;
   double            l;
   double            atr;           // 14 bars
   double            atrSlow;       // 96 bars
   double            high20;        // of the bars before this one
   double            low20;
   double            high120;
   double            low120;
   double            z;             // distance from the 20-bar mean, in standard deviations
   double            width;         // 20-bar standard deviation / slow ATR
   double            move24;        // last 24 bars, in slow ATRs
   double            trend;         // distance from the 120-bar mean, in slow ATRs
   double            efficiency;    // 1 = straight line, 0 = no progress
   double            nightHigh;     // 18:00 to 03:00 New York
   double            nightLow;
   int               closeHour;     // New York hour at the close of the bar
   int               weekday;       // 0 = Sunday
   int               mood;
  };

struct AgentTrade                   // one paper trade of one brain
  {
   int               state;         // 0 none, 1 waits for the next open, 2 open
   int               dir;
   int               mood;
   int               bars;
   bool              chosen;        // the council picked this one
   double            distance;      // entry to stop
   double            fill;
   double            risk;          // loss at the stop with all costs
  };

struct AgentMemory
  {
   double            weight;
   double            mean;
  };

struct AgentChoice
  {
   int               brain;         // -1 = no trade
   int               dir;
   int               mood;
   double            distance;
   double            score;         // expected result in R
   double            confidence;    // share of the risk budget to use, 0.5 to 1
   bool              proven;
  };

AgentTrade  ag_trade[AG_SYMBOLS][AG_BRAINS];
AgentMemory ag_cell[AG_SYMBOLS][AG_BRAINS][AG_MOODS];
AgentMemory ag_pool[AG_BRAINS][AG_MOODS];
int         ag_count[AG_BRAINS];
double      ag_sum[AG_BRAINS];

// Set by the replay and the tests; the live agent only reads the choice.
int         ag_doneDir = 0;
double      ag_doneR = 0.0;

string AgentBrainName(int brain)
  {
   switch(brain)
     {
      case 0: return "Breakout";
      case 1: return "Momentum";
      case 2: return "Pullback";
      case 3: return "Reversion";
      case 4: return "False break";
      case 5: return "Squeeze";
      case 6: return "London open";
      case 7: return "Exhaustion";
     }
   return "?";
  }

string AgentMoodName(int mood)
  {
   switch(mood)
     {
      case 0: return "calm, no direction";
      case 1: return "calm trend";
      case 2: return "nervous, no direction";
      case 3: return "nervous trend";
     }
   return "?";
  }

void AgentReset()
  {
   for(int b = 0; b < AG_BRAINS; b++)
     {
      ag_count[b] = 0;
      ag_sum[b] = 0.0;
      for(int m = 0; m < AG_MOODS; m++)
        {
         ag_pool[b][m].weight = 0.0;
         ag_pool[b][m].mean = 0.0;
        }
      for(int s = 0; s < AG_SYMBOLS; s++)
        {
         ag_trade[s][b].state = 0;
         ag_trade[s][b].chosen = false;
         for(int m = 0; m < AG_MOODS; m++)
           {
            ag_cell[s][b][m].weight = 0.0;
            ag_cell[s][b][m].mean = 0.0;
           }
        }
     }
  }

//+------------------------------------------------------------------+
//| Eyes: turn bars into a view. Uses bars up to and including t.    |
//+------------------------------------------------------------------+
double AgentTrueRange(const AgentBar &b[], int i)
  {
   return MathMax(b[i].h, b[i - 1].c) - MathMin(b[i].l, b[i - 1].c);
  }

bool AgentLook(const AgentBar &b[], int t, AgentView &v)
  {
   if(t < AG_WARMUP)
      return false;
   v.o = b[t].o;
   v.h = b[t].h;
   v.l = b[t].l;
   v.c = b[t].c;
   v.atr = 0.0;
   v.atrSlow = 0.0;
   for(int i = t - 95; i <= t; i++)
     {
      double range = AgentTrueRange(b, i);
      v.atrSlow += range / 96.0;
      if(i > t - 14)
         v.atr += range / 14.0;
     }
   if(v.atr <= 0.0 || v.atrSlow <= 0.0)
      return false;
   v.high20 = b[t - 1].h;
   v.low20 = b[t - 1].l;
   v.high120 = b[t - 1].h;
   v.low120 = b[t - 1].l;
   double mean20 = 0.0, mean120 = 0.0, square = 0.0, path = 0.0;
   for(int i = t - 120; i <= t; i++)
     {
      if(i < t)
        {
         v.high120 = MathMax(v.high120, b[i].h);
         v.low120 = MathMin(v.low120, b[i].l);
         if(i >= t - 20)
           {
            v.high20 = MathMax(v.high20, b[i].h);
            v.low20 = MathMin(v.low20, b[i].l);
           }
        }
      if(i > t - 120)
         mean120 += b[i].c / 120.0;
      if(i > t - 20)
        {
         mean20 += b[i].c / 20.0;
         path += MathAbs(b[i].c - b[i - 1].c);
        }
     }
   for(int i = t - 19; i <= t; i++)
      square += (b[i].c - mean20) * (b[i].c - mean20) / 19.0;
   double deviation = MathSqrt(square);
   v.z = deviation > 0.0 ? (v.c - mean20) / deviation : 0.0;
   v.width = deviation / v.atrSlow;
   v.move24 = (v.c - b[t - 24].c) / v.atrSlow;
   v.trend = (v.c - mean120) / v.atrSlow;
   v.efficiency = path > 0.0 ? MathAbs(v.c - b[t - 20].c) / path : 0.0;
   long close = b[t].ny + 3600;
   v.closeHour = (int)((close % 86400) / 3600);
   v.weekday = GuardWeekday(close / 86400);
   v.nightHigh = 0.0;
   v.nightLow = 0.0;
   long night = (close / 86400) * 86400 - 6 * 3600;         // yesterday 18:00
   for(int i = t; i > t - 30 && b[i].ny >= night; i--)
      if(b[i].ny < night + 9 * 3600)
        {
         v.nightHigh = v.nightHigh == 0.0 ? b[i].h : MathMax(v.nightHigh, b[i].h);
         v.nightLow = v.nightLow == 0.0 ? b[i].l : MathMin(v.nightLow, b[i].l);
        }
   v.mood = (v.efficiency >= 0.3 ? 1 : 0) + (v.atr > v.atrSlow ? 2 : 0);
   return true;
  }

//+------------------------------------------------------------------+
//| The brains. +1 buy, -1 sell, 0 nothing to say.                   |
//+------------------------------------------------------------------+
int AgentOpinion(int brain, const AgentView &v)
  {
   switch(brain)
     {
      case 0:                                               // a new 20-bar extreme with the trend
         if(v.c > v.high20 && v.trend > 0.0)
            return 1;
         return v.c < v.low20 && v.trend < 0.0 ? -1 : 0;
      case 1:                                               // a strong day goes on
         if(v.move24 > 4.0)
            return 1;
         return v.move24 < -4.0 ? -1 : 0;
      case 2:                                               // a dip inside a trend
         if(v.trend > 2.0 && v.z < -1.0)
            return 1;
         return v.trend < -2.0 && v.z > 1.0 ? -1 : 0;
      case 3:                                               // stretched without direction: go back
         if(v.efficiency >= 0.3)
            return 0;
         if(v.z < -2.0)
            return 1;
         return v.z > 2.0 ? -1 : 0;
      case 4:                                               // looked beyond the extreme and came back
         if(v.l < v.low20 && v.c > v.low20 && v.h <= v.high20)
            return 1;
         return v.h > v.high20 && v.c < v.high20 && v.l >= v.low20 ? -1 : 0;
      case 5:                                               // out of a narrow range
         if(v.width > 0.8)
            return 0;
         if(v.c > v.high20)
            return 1;
         return v.c < v.low20 ? -1 : 0;
      case 6:                                               // London leaves the night range
         if(v.closeHour < 4 || v.closeHour > 7 || v.nightHigh <= 0.0)
            return 0;
         if(v.c > v.nightHigh && v.o <= v.nightHigh)
            return 1;
         return v.c < v.nightLow && v.o >= v.nightLow ? -1 : 0;
      case 7:                                               // a week-long extreme far from the mean: fade it
         if(v.c < v.low120 && v.z < -2.0)
            return 1;
         return v.c > v.high120 && v.z > 2.0 ? -1 : 0;
     }
   return 0;
  }

// Cheap hours only: from the London open until the afternoon in New York.
bool AgentMayEnter(const AgentView &v)
  {
   if(v.weekday == 0 || v.weekday == 6 || v.closeHour < 3 || v.closeHour > 14)
      return false;
   return v.weekday != 5 || v.closeHour <= 11;
  }

// Nothing stays open over the weekend.
bool AgentMustLeave(long nyAtClose, int bars)
  {
   return bars >= AG_MAX_BARS
          || (GuardWeekday(nyAtClose / 86400) == 5 && nyAtClose % 86400 >= 15 * 3600);
  }

//+------------------------------------------------------------------+
//| Memory                                                           |
//+------------------------------------------------------------------+
void AgentLearn(AgentMemory &m, double r)
  {
   double keep = MathPow(0.5, 1.0 / AG_HALF_LIFE);
   m.weight = m.weight * keep + 1.0;
   m.mean += (r - m.mean) / m.weight;
  }

// Expected result of a brain here and now. Starts from zero, moves towards what the brain
// did in this mood on all markets, then towards what it did on this market.
double AgentScore(int s, int brain, int mood)
  {
   double all = ag_pool[brain][mood].mean * ag_pool[brain][mood].weight / (ag_pool[brain][mood].weight + AG_PRIOR);
   double w = ag_cell[s][brain][mood].weight;
   return (ag_cell[s][brain][mood].mean * w + all * AG_PRIOR) / (w + AG_PRIOR);
  }

double AgentDoubt(int s, int brain, int mood)
  {
   return AG_SD / MathSqrt(ag_cell[s][brain][mood].weight + AG_PRIOR);
  }

void AgentFinish(int s, int brain, double exitPrice, double commission)
  {
   double r = (ag_trade[s][brain].dir * (exitPrice - ag_trade[s][brain].fill) - commission) / ag_trade[s][brain].risk;
   int mood = ag_trade[s][brain].mood;
   AgentLearn(ag_cell[s][brain][mood], r);
   AgentLearn(ag_pool[brain][mood], r);
   ag_count[brain]++;
   ag_sum[brain] += r;
   if(ag_trade[s][brain].chosen)
     {
      ag_doneDir = ag_trade[s][brain].dir;
      ag_doneR = r;
     }
   ag_trade[s][brain].state = 0;
   ag_trade[s][brain].chosen = false;
  }

// Move the paper trades through bar t. If stop and target are both inside the bar, the stop counts.
void AgentPaper(int s, const AgentBar &b[], int t, double commission)
  {
   double spread = b[t].spread, slip = 0.25 * b[t].spread;
   for(int k = 0; k < AG_BRAINS; k++)
     {
      if(ag_trade[s][k].state == 0)
         continue;
      int d = ag_trade[s][k].dir;
      // Sells are closed at the ask.
      double extra = d > 0 ? 0.0 : spread;
      if(ag_trade[s][k].state == 1)
        {
         ag_trade[s][k].state = 2;
         ag_trade[s][k].bars = 0;
         ag_trade[s][k].fill = b[t].o + (d > 0 ? spread : 0.0) + d * slip;
         ag_trade[s][k].risk = ag_trade[s][k].distance + slip + commission;
        }
      ag_trade[s][k].bars++;
      double stop = ag_trade[s][k].fill - d * ag_trade[s][k].distance;
      double target = ag_trade[s][k].fill + d * ag_trade[s][k].distance * AG_TARGET_R;
      double open = b[t].o + extra;
      double bad = (d > 0 ? b[t].l : b[t].h) + extra;
      double good = (d > 0 ? b[t].h : b[t].l) + extra;
      if(d * (bad - stop) <= 0.0)
         AgentFinish(s, k, (d * (open - stop) < 0.0 ? open : stop) - d * slip, commission);
      else if(d * (good - target) >= 0.0)
         AgentFinish(s, k, target, commission);
      else if(AgentMustLeave(b[t].ny + 3600, ag_trade[s][k].bars))
         AgentFinish(s, k, b[t].c + extra - d * slip, commission);
     }
  }

//+------------------------------------------------------------------+
//| The council. Call once for every closed bar, oldest first.       |
//| `free` = the agent holds nothing on this market.                 |
//+------------------------------------------------------------------+
void AgentOnBar(int s, const AgentBar &b[], int t, double commission, bool free, bool needProof, AgentChoice &choice)
  {
   choice.brain = -1;
   choice.dir = 0;
   choice.mood = 0;
   choice.distance = 0.0;
   choice.score = 0.0;
   choice.confidence = 0.0;
   choice.proven = false;
   AgentPaper(s, b, t, commission);
   AgentView v;
   if(!AgentLook(b, t, v) || !AgentMayEnter(v))
      return;
   double distance = MathMax(AG_STOP_ATR * v.atr, 5.0 * b[t].spread);
   double buy = 0.0, sell = 0.0, best = 0.0;
   for(int k = 0; k < AG_BRAINS; k++)
     {
      if(ag_trade[s][k].state != 0)
         continue;
      int d = AgentOpinion(k, v);
      if(d == 0)
         continue;
      ag_trade[s][k].state = 1;                             // on paper every opinion is tried
      ag_trade[s][k].dir = d;
      ag_trade[s][k].mood = v.mood;
      ag_trade[s][k].distance = distance;
      double score = AgentScore(s, k, v.mood);
      if(score <= 0.0)
         continue;
      if(d > 0)
         buy += score;
      else
         sell += score;
      if(score > best)
        {
         best = score;
         choice.brain = k;
         choice.dir = d;
        }
     }
   if(choice.brain < 0)
      return;
   choice.mood = v.mood;
   choice.distance = distance;
   choice.score = best;
   choice.confidence = MathMin(1.0, 0.5 + 2.5 * best);
   choice.proven = best > AG_PROOF * AgentDoubt(s, choice.brain, v.mood);
   bool outvoted = choice.dir > 0 ? sell >= buy : buy >= sell;
   if(!free || outvoted || (needProof && !choice.proven))
      choice.brain = -1;
   else
      ag_trade[s][choice.brain].chosen = true;
  }
#endif
