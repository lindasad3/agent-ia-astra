// Reads one set of facts per line, answers with what the MQL5 rules decide.
#include <cstdio>
#include <cmath>
#include <string>
using std::string;
template <class T> T MathMax(T a, T b) { return a > b ? a : b; }
template <class T> T MathMin(T a, T b) { return a < b ? a : b; }
inline double MathFloor(double x) { return std::floor(x); }
inline double MathRound(double x) { return std::round(x); }
#include "GuardCore.mqh"

int main(int argc, char **) {
  if (argc > 1) {                                   // times
    long utc;
    while (scanf("%ld", &utc) == 1) {
      long ny = utc + GuardNewYorkOffset(utc);
      printf("%ld %ld %ld %ld\n", GuardNewYorkOffset(utc), GuardTradingDay(ny), GuardPreviousDay(GuardTradingDay(ny)), GuardSecondsToRollover(ny));
    }
    return 0;
  }
  GuardLimits m = {250, 50, 150, 25, 2, 125, {400, 350, 300, 250}, {20, 15, 10, 5}};
  GuardFacts f;
  double perLot, best;
  int good;
  f.paused = false;
  while (scanf("%lf %lf %lf %lf %lf %lf %lf %d %lf %lf %d %lf", &f.balance, &f.equity, &f.floorLevel, &f.dailyFloor, &f.dayRef,
               &f.dayBalance, &f.threeDayRef, &f.losses, &f.openRisk, &perLot, &good, &best) == 12) {
    int why = 0;
    double b = GuardBudget(m, f, why);
    printf("%.10f %d %.8f %.10f\n", b, why, GuardLots(b, perLot, 0.01, 0.01, 50), GuardPayoutTarget(25000, good, best));
  }
}
