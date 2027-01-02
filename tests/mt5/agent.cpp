// The agent and RiskGuard side by side against the simulated broker, over simulated months.
#include "terminal.hpp"
namespace guard {
#include "guard.inc"
}
#undef GUARD_CORE
#undef GUARD_FILES
#undef GUARD_TIME
namespace agent {
#include "agent.inc"
}
#include <functional>
#include <random>

inline long nyOffset(long utc) { return guard::GuardNewYorkOffset(utc); }
static int failures = 0;
#define CHECK(x) do { if (!(x)) { failures++; printf("line %d: %s\n", __LINE__, #x); } } while (0)
static std::mt19937 rng(3);
static std::map<string, double> drift;
static bool withGuard = true;
static double trends = 0.35;                           // 0 = a pure random walk
static std::function<void()> each;
static std::map<ulong, double> opened;                 // every agent trade and its first volume

static bool heard(const string &what) { for (auto &f : W.files) if (f.first.find("\\out\\") != string::npos && f.second.find(what) != string::npos) return true; return false; }
static bool market() { long ny = W.utc + nyOffset(W.utc), d = guard::GuardWeekday(ny / 86400), s = ny % 86400; return !(d == 6 || (d == 5 && s >= 17 * 3600) || (d == 0 && s < 17 * 3600)); }

static void programs() {
  if (withGuard) { if (W.traded) { W.traded = false; guard::OnTrade(); } guard::OnTimer(); }
  size_t before = W.pos.size();
  agent::OnTimer();
  if (W.pos.size() > before) { auto &p = W.pos.back(); opened[p.ticket] = p.volume; CHECK(p.sl > 0 && p.tp > 0); }
  if (withGuard) { W.traded = false; guard::OnTrade(); }
  if (each) each();
}
static void tick(int seconds) { W.utc += seconds; W.ms += seconds * 1000; }

// One hour: prices drift for a while in one direction, so that some brains have something to find.
static void hour(bool live) {
  if (!market()) { tick(3600); if (live) programs(); return; }
  std::normal_distribution<> z;
  long open = serverTime() / 3600 * 3600;
  std::map<string, MqlRates> bar;
  for (auto &s : W.syms) {
    if (std::uniform_real_distribution<>(0, 1)(rng) < 0.01) drift[s.first] = trends * z(rng);
    bar[s.first] = {open, s.second.bid, s.second.bid, s.second.bid, s.second.bid, (int)std::lround(s.second.spread / s.second.point)};
  }
  if (live) for (int i = 0; i < 20; i++) { programs(); tick(1); }
  for (int i = 0; i < 8; i++) {
    for (auto &s : W.syms) {
      double q = NormalizeDouble(s.second.bid * (1 + 0.0004 * (z(rng) + drift[s.first])), s.second.digits);
      price(s.first, q);
      auto &b = bar[s.first];
      b.high = std::max(b.high, q); b.low = std::min(b.low, q); b.close = q;
    }
    if (live) { tick(440); programs(); } else tick(450);
  }
  if (live) tick(3600 - 20 - 8 * 440);
  for (auto &b : bar) W.rates[b.first].v.push_back(b.second);
}

static void world(double lost = 0) {
  W.syms["EURUSD"] = {1.10000, 0.00006, 0.00001, 100000, 0.01, 0.01, 50, 5, 0, "EUR", false};
  W.syms["GBPUSD"] = {1.27000, 0.00009, 0.00001, 100000, 0.01, 0.01, 50, 5, 0, "GBP", false};
  W.syms["USDJPY"] = {150.000, 0.008, 0.001, 100000, 0.01, 0.01, 50, 3, 0, "USD", true};
  W.syms["XAUUSD"] = {2400.00, 0.25, 0.01, 100, 0.01, 0.01, 50, 2, 0, "XAU", false};
  W.utc = 1767222000;                                  // 31 December 2025, 23:00 UTC
  deposit(25000);
  if (lost > 0) { addDeal(0, DEAL_ENTRY_IN, 9001, 1, 0, 0, 0); addDeal(1, DEAL_ENTRY_OUT, 9001, 1, -lost, 0, 0); }
  W.next = 10000;
  for (int i = 0; i < 24 * 150; i++) hour(false);
  guard::InpMode = guard::MODE_ENFORCE;
  agent::InpAccount = 777;
  W.traded = false;
  if (withGuard) { CHECK(guard::OnInit() == 0); guard::OnTimer(); }
  CHECK(agent::OnInit() == 0);
}
static void months(int n) { for (int i = 0; i < 24 * 30 * n; i++) hour(true); }

static std::map<string, std::function<void()>> S = {
{"trades_alone_and_inside_the_limits", [] {
  world();
  each = [] {
    std::map<string, int> per;
    for (auto &p : W.pos) { per[p.symbol]++; CHECK(p.magic == 260829); if (opened.count(p.ticket)) CHECK(p.volume == opened[p.ticket]); }
    for (auto &x : per) CHECK(x.second == 1);
    CHECK(guard::g_facts.openRisk <= 25.25);
    long ny = W.utc + nyOffset(W.utc);
    if (guard::GuardWeekday(ny / 86400) == 5 && ny % 86400 > 15 * 3600 + 600) CHECK(W.pos.empty());
    if (failures > 5) exit(1);
  };
  double lowest = 1e9;
  for (int m = 0; m < 4; m++) { months(1); lowest = std::min(lowest, W.balance); }
  printf("%d trades, balance %.2f\n%s\n", (int)opened.size(), W.balance, agent::Results().c_str());
  CHECK(opened.size() > 40);
  CHECK(heard("AGENT. BUY") && heard("Brain: ") && heard("Daily report"));
  CHECK(!heard("reduced to") && !heard("closed. Reason: it risks"));      // its sizes need no correction
  CHECK(W.comment.find("APEX AGENT") != string::npos || W.comment.find("RISK GUARD") != string::npos);
}},
{"a_restart_remembers_everything", [] {
  agent::InpCommissionPerLot = 0;                      // in MT5 it follows the latest price, a tiny difference
  world(); months(1);
  for (int i = 0; i < 20; i++) programs();
  std::vector<double> a, b;
  auto state = [](std::vector<double> &v) { for (auto &s : agent::ag_cell) for (auto &k : s) for (auto &m : k) { v.push_back(m.mean); v.push_back(m.weight); } };
  state(a);
  CHECK(agent::OnInit() == 0); programs(); for (int i = 0; i < 20; i++) programs();
  state(b);
  double worst = 0, size = 0;
  for (size_t i = 0; i < a.size(); i++) worst = std::max(worst, std::fabs(a[i] - b[i])), size += std::fabs(a[i]);
  printf("largest difference %g\n", worst);
  CHECK(worst < 1e-9 && size > 1);
}},
{"without_the_guard_nothing_is_opened", [] { withGuard = false; world(); months(1); CHECK(opened.empty() && heard("RiskGuard is not running")); }},
{"a_guard_that_dies_stops_the_agent", [] { world(); months(1); size_t n = opened.size(); CHECK(n > 0); withGuard = false; tick(60); months(1); CHECK(opened.size() == n); }},
{"four_hundred_dollars_left_is_too_little", [] { world(850); months(1); CHECK(opened.empty() && heard("the agent needs $500.00")); }},
{"only_the_named_account", [] { world(); agent::InpAccount = 778; CHECK(agent::OnInit() == INIT_PARAMETERS_INCORRECT); }},
{"big_news_keeps_it_out", [] {
  world();
  for (long t = W.utc; t < W.utc + 31 * 86400; t += 1800) for (auto c : {"USD"}) W.news.push_back({3, t + 10 * 3600 - 36000 + 7 * 3600 - 5 * 3600, c});
  for (auto &n : W.news) CHECK(n.event_id == 3);
  months(1);
  CHECK(opened.empty() && heard("big news is close"));
}},
{"small_news_does_not_matter", [] { world(); for (long t = W.utc; t < W.utc + 40 * 86400; t += 1800) W.news.push_back({1, t, "USD"}); months(1); CHECK(!opened.empty()); }},
{"a_refused_order_is_not_repeated", [] {
  world();
  int refused = 0;
  each = [&] { static int last = 0; if (W.requests > last) { refused++; last = W.requests; } W.failNext = 1; };
  W.failNext = 1;
  months(1);
  CHECK(opened.empty() && refused > 5 && W.requests == refused && heard("was refused by the broker"));
}},
{"algo_trading_off", [] { world(); W.algo = false; months(1); CHECK(opened.empty() && W.requests == 0 && heard("Algo Trading is off")); }},
{"proof_mode_is_stricter", [] { trends = 0; world(); months(1); size_t loose = opened.size(); CHECK(loose > 0);
  W = World(); rng.seed(3); drift.clear(); opened.clear(); agent::g_nextOrder = 0; ArrayResize(agent::g_noteKey, 0); ArrayResize(agent::g_noteAt, 0);
  ArrayResize(guard::g_noteKey, 0); ArrayResize(guard::g_noteAt, 0); ArrayResize(guard::g_tryTicket, 0); ArrayResize(guard::g_tryAt, 0);
  agent::InpMode = agent::AGENT_PROOF; world(); months(1); printf("%d against %d\n", (int)opened.size(), (int)loose); CHECK(opened.size() < loose / 2); }},
{"its_old_trades_are_closed", [] {
  world();
  each = [] { for (auto &p : W.pos) { p.sl = p.sl; CHECK(serverTime() - p.time < 50 * 3600 + 2 * 86400); } };
  months(2); CHECK(opened.size() > 10);
}},
};

int main(int argc, char **argv) {
  if (argc < 2) { for (auto &s : S) printf("%s\n", s.first.c_str()); return 0; }
  S.at(argv[1])();
  return failures > 0;
}
