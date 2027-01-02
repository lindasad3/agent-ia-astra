// Runs the agent's own code over past years, bar by bar, on all markets together.
// stdin: number of markets; per market: number of bars and commission in price units;
// then the bars. stdout: one line per trade the council chose.
#include "terminal.hpp"
#include "GuardCore.mqh"
#include "core.inc"
inline long nyOffset(long) { return 0; }

int main(int argc, char **argv) {
  int mode = argc > 1 ? atoi(argv[1]) : 0;               // 0 learning, 1 only with proof, 2 every opinion
  int n;
  if (scanf("%d", &n) != 1) return 1;
  std::vector<Arr<AgentBar>> bars(n);
  std::vector<double> commission(n);
  for (int s = 0; s < n; s++) {
    int k;
    if (scanf("%d %lf", &k, &commission[s]) != 2) return 1;
    bars[s].v.resize(k);
    for (auto &b : bars[s].v) if (scanf("%ld %lf %lf %lf %lf %lf", &b.ny, &b.o, &b.h, &b.l, &b.c, &b.spread) != 6) return 1;
  }
  AgentReset();
  std::vector<int> at(n, 0);
  std::vector<bool> busy(n, false);
  std::vector<long> opened(n, 0);
  std::vector<AgentChoice> last(n);
  while (true) {
    int s = -1;                                          // the market with the oldest unseen bar
    for (int i = 0; i < n; i++) if (at[i] < (int)bars[i].v.size() && (s < 0 || bars[i][at[i]].ny < bars[s][at[s]].ny)) s = i;
    if (s < 0) break;
    int t = at[s]++;
    AgentChoice c;
    ag_doneDir = 0;
    if (mode == 2) {
      int before[AG_BRAINS]; double sum[AG_BRAINS];
      for (int k = 0; k < AG_BRAINS; k++) before[k] = ag_count[k], sum[k] = ag_sum[k];
      AgentOnBar(s, bars[s], t, commission[s], false, false, c);
      for (int k = 0; k < AG_BRAINS; k++) if (ag_count[k] > before[k]) printf("%ld %ld %d %d 0 0 %.6f 0 0\n", bars[s][t].ny, bars[s][t].ny, s, k, ag_sum[k] - sum[k]);
      continue;
    }
    // A finished trade is known only after the bar, so the market is free from the next bar on.
    AgentOnBar(s, bars[s], t, commission[s], !busy[s], mode == 1, c);
    if (ag_doneDir != 0) { printf("%ld %ld %d %d %d %d %.6f %.4f %.4f\n", opened[s], bars[s][t].ny + 3600, s, last[s].brain, last[s].mood, ag_doneDir, ag_doneR, last[s].score, last[s].confidence); busy[s] = false; }
    if (c.brain >= 0) { busy[s] = true; opened[s] = bars[s][t].ny + 3600; last[s] = c; }
  }
}
