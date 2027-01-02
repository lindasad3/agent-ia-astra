// Reads: number of days, 7 interest differentials, the month being traded, then time, 7 opens and 7
// closes per day. Writes the plan for each of the last `k` days as if it were today.
#include "terminal.hpp"
#include "MacroCore.mqh.inc"
inline long nyOffset(long) { return 0; }
int main() {
  int n, k;
  if (scanf("%d %d", &n, &k) != 2) return 1;
  Arr<double> diff; ArrayResize(diff, MC_N);
  for (int i = 0; i < MC_N; i++) if (scanf("%lf", &diff[i]) != 1) return 1;
  Arr<MacroDay> all; ArrayResize(all, n);
  for (int t = 0; t < n; t++) {
    if (scanf("%ld", &all[t].time) != 1) return 1;
    for (int i = 0; i < MC_N; i++) if (scanf("%lf", &all[t].o[i]) != 1) return 1;
    for (int i = 0; i < MC_N; i++) if (scanf("%lf", &all[t].c[i]) != 1) return 1;
  }
  for (int m = n - k; m < n; m += 1) {
    Arr<MacroDay> d; d.v.assign(all.v.begin(), all.v.begin() + m);
    MacroPlan p;
    if (!MacroDecide(d, diff, MacroMonth(all[m].time), p)) { printf("no\n"); continue; }
    printf("%ld %d", all[m - 1].time, p.fear);
    for (double x : p.w) printf(" %.12g", x);
    for (double x : p.share) printf(" %.12g", x);
    printf("\n");
  }
}
