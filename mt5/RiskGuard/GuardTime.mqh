//+------------------------------------------------------------------+
//| GuardTime.mqh - New York time inside MT5, used by both programs. |
//+------------------------------------------------------------------+
#ifndef GUARD_TIME
#define GUARD_TIME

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
#endif
