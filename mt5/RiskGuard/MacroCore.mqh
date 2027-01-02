//+------------------------------------------------------------------+
//| MacroCore.mqh - four currency brains from the academic papers    |
//| and the council that shares the risk between them. No MT5 calls. |
//| The project tests compare every number with apex/currency.py.    |
//+------------------------------------------------------------------+
#ifndef MACRO_CORE
#define MACRO_CORE

#define MC_N       7              // EUR GBP AUD NZD CAD CHF JPY, all priced in dollars
#define MC_BRAINS  4
#define MC_MONTH   21
#define MC_LEAST   1000           // daily bars needed
#define MC_COST    0.0003         // round trip, as a share of price
#define MC_MARKUP  0.01           // what the broker keeps of the interest, per year

struct MacroDay
  {
   long              time;
   double            o[MC_N];
   double            c[MC_N];
  };

struct MacroRow
  {
   double            w[MC_N];
  };

struct MacroPlan
  {
   double            w[MC_N];            // share of capital per currency, positive = long against the dollar
   double            share[MC_BRAINS];   // how much the council listens to each brain
   double            view[MC_BRAINS * MC_N];
   double            vol[MC_N];          // daily volatility
   bool              fear;
  };

string MacroCurrency(int i)
  {
   switch(i)
     {
      case 0: return "EUR";
      case 1: return "GBP";
      case 2: return "AUD";
      case 3: return "NZD";
      case 4: return "CAD";
      case 5: return "CHF";
     }
   return "JPY";
  }

string MacroBrain(int b)
  {
   switch(b)
     {
      case 0: return "Momentum";
      case 1: return "Trend";
      case 2: return "Carry";
     }
   return "Dollar";
  }

int MacroMonth(long time)
  {
   long z = time / 86400 + 719468;
   long doe = z % 146097;
   long yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365;
   long doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
   long mp = (5 * doy + 2) / 153;
   return (int)(mp < 10 ? mp + 3 : mp - 9);
  }

// Half a unit in each of the two highest scores, minus half in each of the two lowest.
void MacroExtremes(const double &score[], double &w[])
  {
   for(int i = 0; i < MC_N; i++)
     {
      int rank = 1;                                      // equal scores keep their order
      for(int j = 0; j < MC_N; j++)
         if(score[j] < score[i] || (score[j] == score[i] && j < i))
            rank++;
      w[i] = rank > MC_N - 2 ? 0.5 : rank <= 2 ? -0.5 : 0.0;
     }
  }

double MacroSign(double x)
  {
   return x > 0.0 ? 1.0 : x < 0.0 ? -1.0 : 0.0;
  }

// Linear interpolation between the ordered values, like numpy.
double MacroQuantile(const double &x[], int from, int to, double q)
  {
   double s[];
   int n = to - from + 1;
   ArrayResize(s, n);
   for(int i = 0; i < n; i++)
     {
      double v = x[from + i];
      int k = i;
      while(k > 0 && s[k - 1] > v)
        {
         s[k] = s[k - 1];
         k--;
        }
      s[k] = v;
     }
   double at = q * (n - 1);
   int lo = (int)MathFloor(at);
   int hi = lo + 1 < n ? lo + 1 : lo;
   return s[lo] + (s[hi] - s[lo]) * (at - lo);
  }

// The whole history is replayed at every decision, so a restart changes nothing.
// `diff` is the yearly interest above the dollar; `nowMonth` the month of the day about to be traded.
bool MacroDecide(const MacroDay &d[], const double &diff[], int nowMonth, MacroPlan &plan)
  {
   int n = ArraySize(d);
   if(n < MC_LEAST)
      return false;
   MacroRow total[];
   MacroRow monthly[];                                   // carry before the fear filter
   MacroRow last[];                                      // yesterday's decision of each brain
   MacroRow before[];                                    // and the one before
   double move[], calm[], pnl[], score[], w[];
   ArrayResize(total, n);
   ArrayResize(monthly, MC_BRAINS);
   ArrayResize(last, MC_BRAINS);
   ArrayResize(before, MC_BRAINS);
   ArrayResize(move, n);
   ArrayResize(calm, n);
   ArrayResize(pnl, n * MC_BRAINS);
   ArrayResize(score, MC_N);
   ArrayResize(w, MC_N);
   double mean[MC_N], s1[MC_N], wsum[MC_N], wsq[MC_N], vol[MC_N];
   double keep = 1.0 - 2.0 / 61.0;
   double average = 0.0;
   for(int i = 0; i < MC_N; i++)
     {
      mean[i] = 0.0;
      s1[i] = 0.0;
      wsum[i] = 0.0;
      wsq[i] = 0.0;
      vol[i] = 0.0;
      total[0].w[i] = 0.0;
      average += diff[i] / MC_N;
     }
   for(int b = 0; b < MC_BRAINS; b++)
     {
      plan.share[b] = 0.0;
      pnl[b] = 0.0;
      for(int i = 0; i < MC_N; i++)
        {
         monthly[b].w[i] = 0.0;
         last[b].w[i] = 0.0;
         before[b].w[i] = 0.0;
        }
     }
   move[0] = 0.0;
   calm[0] = 0.0;
   bool fear = false;
   for(int t = 1; t < n; t++)
     {
      move[t] = 0.0;
      for(int i = 0; i < MC_N; i++)
        {
         if(d[t].c[i] <= 0.0 || d[t - 1].c[i] <= 0.0 || d[t].o[i] <= 0.0)
            return false;
         double r = MathLog(d[t].c[i] / d[t - 1].c[i]);
         move[t] += MathAbs(r) / MC_N;
         r += diff[i] / 252.0;
         total[t].w[i] = total[t - 1].w[i] + r;
         // exponentially weighted volatility, 60 days
         wsum[i] = wsum[i] * keep + 1.0;
         wsq[i] = wsq[i] * keep * keep + 1.0;
         s1[i] *= keep;
         double step = r - mean[i];
         mean[i] += step / wsum[i];
         s1[i] += step * (r - mean[i]);
         if(t >= 60)
            vol[i] = MathSqrt(s1[i] / (wsum[i] - wsq[i] / wsum[i]));
        }
      calm[t] = 0.0;
      if(t >= MC_MONTH)
         for(int k = 0; k < MC_MONTH; k++)
            calm[t] += move[t - k] / MC_MONTH;
      fear = false;
      if(t >= MC_MONTH + 251 && t >= n - 300)            // older days no longer matter for the plan
        {
         int from = t - 503 > MC_MONTH ? t - 503 : MC_MONTH;
         fear = calm[t] > MacroQuantile(calm, from, t, 0.8);
        }
      // What each brain earned from today's open to the next, holding yesterday's decision.
      for(int b = 0; b < MC_BRAINS; b++)
        {
         pnl[t * MC_BRAINS + b] = 0.0;
         if(t + 1 < n)
            for(int i = 0; i < MC_N; i++)
               pnl[t * MC_BRAINS + b] += last[b].w[i] * (d[t + 1].o[i] / d[t].o[i] - 1.0 + diff[i] / 252.0)
                                         - MathAbs(last[b].w[i]) * MC_MARKUP / 252.0
                                         - MathAbs(last[b].w[i] - before[b].w[i]) * MC_COST / 2.0;
        }
      int next = t + 1 < n ? MacroMonth(d[t + 1].time) : nowMonth;
      if(next != MacroMonth(d[t].time))
        {
         if(t > MC_MONTH)
           {
            for(int i = 0; i < MC_N; i++)
               score[i] = total[t].w[i] - total[t - MC_MONTH].w[i];
            MacroExtremes(score, w);
            for(int i = 0; i < MC_N; i++)
               monthly[0].w[i] = w[i];
           }
         if(t > 12 * MC_MONTH)
            for(int i = 0; i < MC_N; i++)
               monthly[1].w[i] = MacroSign(total[t].w[i] - total[t - 12 * MC_MONTH].w[i])
                                 * 0.10 / MathMax(vol[i] * MathSqrt(252.0), 0.03) / MC_N;
         MacroExtremes(diff, w);
         for(int i = 0; i < MC_N; i++)
           {
            monthly[2].w[i] = w[i];
            monthly[3].w[i] = MacroSign(average) / MC_N;
           }
         // Equal risk: each brain's share falls with its own volatility over the past year.
         if(t > 126)
           {
            double sum = 0.0;
            for(int b = 0; b < MC_BRAINS; b++)
              {
               int from = t - 252 > 0 ? t - 252 : 0;     // up to yesterday's result
               double m = 0.0, v = 0.0;
               for(int k = from; k < t; k++)
                  m += pnl[k * MC_BRAINS + b] / (t - from);
               for(int k = from; k < t; k++)
                  v += MathPow(pnl[k * MC_BRAINS + b] - m, 2.0) / (t - from - 1);
               plan.share[b] = 1.0 / MathMax(MathSqrt(v) * MathSqrt(252.0), 0.02);
               sum += plan.share[b];
              }
            for(int b = 0; b < MC_BRAINS; b++)
               plan.share[b] /= sum;
           }
        }
      for(int b = 0; b < MC_BRAINS; b++)
         for(int i = 0; i < MC_N; i++)
           {
            before[b].w[i] = last[b].w[i];
            last[b].w[i] = b == 2 && fear ? 0.0 : monthly[b].w[i];
           }
     }
   plan.fear = fear;
   for(int i = 0; i < MC_N; i++)
     {
      plan.w[i] = 0.0;
      plan.vol[i] = vol[i];
      for(int b = 0; b < MC_BRAINS; b++)
        {
         plan.view[b * MC_N + i] = last[b].w[i];
         plan.w[i] += plan.share[b] * last[b].w[i];
        }
     }
   return true;
  }
#endif
