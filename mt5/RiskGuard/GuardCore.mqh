//+------------------------------------------------------------------+
//| GuardCore.mqh - the risk rules, free of any MT5 call.            |
//| Written in the common subset of MQL5 and C++ so that the project |
//| tests can compile it and compare it with apex/risk.py.           |
//+------------------------------------------------------------------+
#ifndef GUARD_CORE
#define GUARD_CORE

#define GUARD_TIERS 4

// Why the budget is what it is. The first five mean "no new trades".
#define R_BREACHED     1
#define R_LOCKDOWN     2
#define R_LOSSES       3
#define R_DAY_PROFIT   4
#define R_PAUSED       5
#define R_TIER        10
#define R_OPEN_RISK   11
#define R_TO_LOCKDOWN 12
#define R_DAILY       13
#define R_THREE_DAY   14

struct GuardLimits
  {
   double            lockdown;
   double            maxDaily;
   double            maxThreeDay;
   double            maxOpenRisk;
   int               maxLosses;
   double            stopDayProfit;
   double            tierFloor[GUARD_TIERS];
   double            tierRisk[GUARD_TIERS];
  };

struct GuardFacts
  {
   double            balance;
   double            equity;        // without positions that are still being judged
   double            floorLevel;    // the firm's overall limit
   double            dailyFloor;    // the firm's daily limit
   double            dayRef;        // higher of balance and equity at the last rollover
   double            dayBalance;    // balance at the last rollover
   double            threeDayRef;   // highest dayRef of the last three trading days
   int               losses;        // consecutive losing trades today
   double            openRisk;      // planned loss of the accepted positions
   bool              paused;
  };

double GuardRemaining(const GuardFacts &f)
  {
   return MathMin(f.balance, f.equity) - MathMax(f.floorLevel, f.dailyFloor);
  }

double GuardTierRisk(const GuardLimits &m, double remaining)
  {
   for(int i = 0; i < GUARD_TIERS; i++)
      if(remaining > m.tierFloor[i])
         return m.tierRisk[i];
   return 0.0;
  }

// Largest planned loss a new trade may have right now, and which rule decides it.
double GuardBudget(const GuardLimits &m, const GuardFacts &f, int &reason)
  {
   double remaining = GuardRemaining(f);
   if(remaining <= 0.0)          { reason = R_BREACHED;   return 0.0; }
   if(remaining <= m.lockdown)   { reason = R_LOCKDOWN;   return 0.0; }
   if(f.losses >= m.maxLosses)   { reason = R_LOSSES;     return 0.0; }
   if(f.balance - f.dayBalance >= m.stopDayProfit)
                                 { reason = R_DAY_PROFIT; return 0.0; }
   if(f.paused)                  { reason = R_PAUSED;     return 0.0; }
   double worst = MathMin(f.balance, f.equity);
   double best = GuardTierRisk(m, remaining);
   reason = R_TIER;
   double x = m.maxOpenRisk - f.openRisk;
   if(x < best) { best = x; reason = R_OPEN_RISK; }
   x = remaining - m.lockdown - f.openRisk;
   if(x < best) { best = x; reason = R_TO_LOCKDOWN; }
   x = m.maxDaily - (f.dayRef - worst) - f.openRisk;
   if(x < best) { best = x; reason = R_DAILY; }
   x = m.maxThreeDay - (f.threeDayRef - worst) - f.openRisk;
   if(x < best) { best = x; reason = R_THREE_DAY; }
   return MathMax(0.0, best);
  }

// Lots that fit the budget, rounded down; 0 if even the minimum is too big.
double GuardLots(double budget, double lossPerLot, double lotStep, double minLot, double maxLot)
  {
   if(budget <= 0.0 || lossPerLot <= 0.0 || lotStep <= 0.0)
      return 0.0;
   double lots = MathFloor(budget / lossPerLot / lotStep + 1e-9) * lotStep;
   lots = MathRound(MathMin(lots, maxLot) * 1e8) / 1e8;
   return lots < minLot - 1e-9 ? 0.0 : lots;
  }

// Total profit at which a payout could be requested, given the days so far.
double GuardPayoutTarget(double initial, int goodDays, double bestDay)
  {
   double need = MathMax(0.01 * initial, bestDay / 0.15);
   if(goodDays < 5)
      need = MathMax(need, 0.005 * initial / 0.15);
   return need;
  }

//--- time: seconds since 1970 -------------------------------------------------
int GuardWeekday(long day)               // days since 1970 -> 0 = Sunday
  {
   return (int)((day + 4) % 7);
  }

long GuardDaysTo(long year, long month, long dayOfMonth)   // civil date -> days since 1970
  {
   long y = month <= 2 ? year - 1 : year;
   long era = y / 400;
   long yoe = y - era * 400;
   long mp = (month + 9) % 12;
   long doy = (153 * mp + 2) / 5 + dayOfMonth - 1;
   long doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
   return era * 146097 + doe - 719468;
  }

long GuardNthSunday(long year, long month, int nth)
  {
   long first = GuardDaysTo(year, month, 1);
   return first + (7 - GuardWeekday(first)) % 7 + 7 * (nth - 1);
  }

long GuardNewYorkOffset(long utc)        // -4 h in US summer time, else -5 h
  {
   long year = 1970 + (long)((double)(utc / 86400) / 365.2425);
   if(utc >= GuardDaysTo(year + 1, 1, 1) * 86400)
      year++;
   if(utc < GuardDaysTo(year, 1, 1) * 86400)
      year--;
   long begins = GuardNthSunday(year, 3, 2) * 86400 + 7 * 3600;    // 02:00 EST
   long ends = GuardNthSunday(year, 11, 1) * 86400 + 6 * 3600;     // 02:00 EDT
   return (utc >= begins && utc < ends) ? -4 * 3600 : -5 * 3600;
  }

// The firm's day runs from 17:00 to 17:00 New York. Weekend time belongs to Monday.
long GuardTradingDay(long newYork)
  {
   long day = (newYork + 7 * 3600) / 86400;
   int w = GuardWeekday(day);
   if(w == 6)
      return day + 2;
   if(w == 0)
      return day + 1;
   return day;
  }

long GuardPreviousDay(long day)
  {
   return GuardWeekday(day) == 1 ? day - 3 : day - 1;
  }

long GuardSecondsToRollover(long newYork)
  {
   return 86400 - (newYork + 7 * 3600) % 86400;
  }

string GuardReason(int reason)
  {
   switch(reason)
     {
      case R_BREACHED:    return "the firm's limit is reached";
      case R_LOCKDOWN:    return "lockdown, too little drawdown left";
      case R_LOSSES:      return "too many losses in a row, wait for the next day";
      case R_DAY_PROFIT:  return "today already counts towards a payout";
      case R_PAUSED:      return "paused by you";
      case R_TIER:        return "limit per trade";
      case R_OPEN_RISK:   return "limit on combined open risk";
      case R_TO_LOCKDOWN: return "distance to lockdown";
      case R_DAILY:       return "daily loss limit";
      case R_THREE_DAY:   return "three-day loss limit";
     }
   return "unknown";
  }
#endif
