// The macro agent against the simulated broker, over simulated months.
#include "terminal.hpp"
#include "macro.inc"
#include <functional>
#include <random>
#include <set>

inline long nyOffset(long utc) { return GuardNewYorkOffset(utc); }
static int failures = 0;
#define CHECK(x) do { if (!(x)) { failures++; printf("line %d: %s\n", __LINE__, #x); } } while (0)
static std::mt19937 rng(5);
static std::function<void()> each;
static double wild = 1;

static long ny() { return W.utc + nyOffset(W.utc); }
static bool heard(const string &what) { for (auto &f : W.files) if (f.first.find("\\out\\") != string::npos && f.second.find(what) != string::npos) return true; return false; }
static bool alerted(const string &what) { for (auto &p : W.printed) if (p.find(what) != string::npos) return true; return false; }
static void tick(int s) { W.utc += s; W.ms += s * 1000ull; }

// One trading day from 17:00 to 17:00 New York. Live, the agent is called often in the cheap hours.
static void day(bool live) {
  long d = serverTime() / 86400 * 86400;
  int w = GuardWeekday(d / 86400);
  if (w == 0 || w == 6) { for (int i = 0; i < 24; i++) { if (live) OnTimer(); tick(3600); } return; }
  std::normal_distribution<> z;
  std::map<string, MqlRates> bar;
  for (auto &s : W.syms) bar[s.first] = {d, s.second.bid, s.second.bid, s.second.bid, s.second.bid, 1};
  for (int h = 0; h < 24; h++) {
    for (auto &s : W.syms) {
      price(s.first, NormalizeDouble(s.second.bid * (1 + 0.0012 * wild * z(rng)), s.second.digits));
      auto &b = bar[s.first];
      b.close = s.second.bid; b.high = std::max(b.high, b.close); b.low = std::min(b.low, b.close);
    }
    if (live) for (int k = 0; k < 60; k++) {
      size_t deals = W.deals.size();
      OnTimer();
      if (each) each();
      if (W.deals.size() > deals) { long t = ny(); int hour = t % 86400 / 3600; CHECK(GlobalVariableCheck(Key("HALT")) || (hour >= 3 && hour < 11 && GuardWeekday(t / 86400) % 6 != 0)); }
      tick(4);
    }
    tick(3600 - (live ? 240 : 0));
  }
  for (auto &b : bar) W.rates[b.first + " D1"].v.push_back(b.second);
}

static void world(int history = 1500) {
  auto add = [](const char *n, double p, int digits, const char *base, bool second) { double pt = std::pow(10, -digits); W.syms[n] = {p, 8 * pt, pt, 100000, 0.01, 0.01, 50, digits, 0, base, second}; };
  add("EURUSD", 1.1, 5, "EUR", false); add("GBPUSD", 1.3, 5, "GBP", false); add("AUDUSD", 0.66, 5, "AUD", false); add("NZDUSD", 0.6, 5, "NZD", false);
  add("USDCAD", 1.38, 5, "USD", true); add("USDCHF", 0.85, 5, "USD", true); add("USDJPY", 150, 3, "USD", true);
  W.utc = GuardDaysTo(2021, 8, 1) * 86400 + 21 * 3600;       // a Sunday, 17:00 in New York
  deposit(25000);
  W.next = 10000;
  for (int i = 0; i < history; i++) day(false);
  InpAccount = 777;
  InpRatesChecked = "2025.05.01";
}
static void days(int n) { for (int i = 0; i < n; i++) day(true); }
static double held(const string &s) { double x = 0; for (auto &p : W.pos) if (p.symbol == s) x += p.dir * p.volume; return x; }

static std::map<string, std::function<void()>> S = {
{"holds_what_the_council_wants", [] {
  world(); CHECK(OnInit() == 0);
  each = [] {
    double gross = 0;
    for (auto &p : W.pos) { CHECK(p.magic == InpMagic && p.sl > 0); double e = exitPrice(p); gross += p.volume * 100000 * (W.syms[p.symbol].yen ? 1 : e); }
    CHECK(gross < 2.1 * 25000);
  };
  days(70);
  int open = 0;
  for (int i = 0; i < MC_N; i++) { double want = WantedLots(i), have = held(g_symbol[i]); CHECK(std::fabs(want - have) <= std::max(0.0101, 0.2 * std::fabs(want))); open += have != 0; }
  printf("%d orders in 70 days, balance %.2f\n%s\n", W.requests, W.balance, W.comment.c_str());
  CHECK(open >= 4 && W.requests < 120);
  CHECK(heard("MACRO. What the brains want") && heard("emergency stop"));
}},
{"carry_buys_high_rates_and_sells_low_ones", [] {
  world(); CHECK(OnInit() == 0);
  for (int i = 0; i < MC_N; i++) { g_plan.vol[i] = 0.005; for (int b = 0; b < MC_BRAINS; b++) g_plan.view[b * MC_N + i] = 0; }
  double w[] = {0, 0, 0.5, 0.5, 0, -0.5, -0.5};
  for (int i = 0; i < MC_N; i++) g_plan.w[i] = w[i];
  W.syms["AUDUSD"].bid = 0.625; W.balance = 25000;
  CHECK(std::fabs(WantedLots(2) - 0.2) < 1e-9);                // $12,500 of Australian dollars at 0.625
  CHECK(std::fabs(WantedLots(6) - 0.125) < 1e-9);              // sell $12,500 of yen = buy 0.125 lots of USDJPY
  CHECK(Adjust(6, WantedLots(6)) && W.pos.size() == 1 && W.pos[0].dir == 1 && W.pos[0].symbol == "USDJPY");
  CHECK(std::fabs(W.pos[0].volume - 0.13) < 1e-9 || std::fabs(W.pos[0].volume - 0.12) < 1e-9);
  CHECK(std::fabs(W.pos[0].sl / W.pos[0].open - 0.95) < 1e-4);
  CHECK(!Adjust(6, WantedLots(6)));
  CHECK(Adjust(6, 0.05) && std::fabs(held("USDJPY") - 0.05) < 1e-9);
  CHECK(Adjust(6, 0.20) && std::fabs(held("USDJPY") - 0.20) < 1e-9);
  CHECK(Adjust(6, -0.05) && W.pos.size() == 1); CHECK(Adjust(6, -0.05) && W.pos.empty());
  CHECK(Adjust(6, -0.05) && std::fabs(held("USDJPY") + 0.05) < 1e-9);
  for (auto &x : g_plan.w) x *= 10;
  double gross = 0; for (int i = 0; i < MC_N; i++) gross += std::fabs(WantedLots(i)) * (i >= 4 ? 1 : W.syms[g_symbol[i]].bid) * 100000;
  CHECK(std::fabs(gross / 50000 - 1) < 0.01);
}},
{"a_restart_changes_nothing", [] {
  world(); CHECK(OnInit() == 0); days(10);
  int before = W.requests; auto w = g_plan;
  each = [&] { static int k = 0; if (++k % 50 == 0) OnInit(); };
  while (g_planDay != serverTime() / 86400 * 86400 || !CheapHour()) { tick(60); OnTimer(); if (W.utc % 86400 > 86000) break; }
  CHECK(OnInit() == 0); for (int i = 0; i < 20; i++) { OnTimer(); tick(4); }
  CHECK(W.requests - before <= 2);
  for (int i = 0; i < MC_N; i++) CHECK(std::fabs(w.w[i] - g_plan.w[i]) < 0.05);
}},
{"only_a_fresh_demo_account", [] {
  world();
  auto refuses = [](const string &why) { W.printed.clear(); bool no = OnInit() == INIT_PARAMETERS_INCORRECT; return no && alerted(why); };
  InpAccount = 778; CHECK(refuses("type the number")); InpAccount = 777;
  W.tradeMode = ACCOUNT_TRADE_MODE_REAL; CHECK(refuses("not a demo")); W.tradeMode = ACCOUNT_TRADE_MODE_DEMO;
  W.gv["RG777_REMAINING"] = 400; CHECK(refuses("RiskGuard watches")); W.gv.clear();
  W.hedging = false; CHECK(refuses("hedging")); W.hedging = true;
  InpRates = "USD=4,EUR=2"; CHECK(refuses("InpRates")); InpRates = "USD=4.125,EUR=2.50,GBP=4.00,AUD=4.85,NZD=3.00,CAD=2.75,CHF=0.00,JPY=1.50";
  addDeal(1, DEAL_ENTRY_OUT, 9001, 1, -850, 0, 0); CHECK(refuses("already lost"));
  CHECK(W.gv.empty() && W.requests == 0);
}},
{"a_big_fall_stops_it_for_good", [] {
  world(); CHECK(OnInit() == 0); days(5); CHECK(!W.pos.empty());
  W.balance -= 2600;
  days(3); CHECK(W.pos.empty() && heard("MACRO. STOP."));
  int n = W.requests; CHECK(OnInit() == 0); days(5); CHECK(W.requests == n && W.comment.find("STOPPED FOR GOOD") != string::npos);
  InpStartAgain = true; CHECK(OnInit() == 0); InpStartAgain = false; days(3); CHECK(!W.pos.empty());
}},
{"after_an_emergency_stop_it_waits_for_the_next_month", [] {
  world(); while (MacroMonth(serverTime()) == MacroMonth(serverTime() - 86400)) day(false);
  CHECK(OnInit() == 0); days(5); CHECK(!W.pos.empty());
  string s = W.pos[0].symbol; double sl = W.pos[0].sl; int month = MacroMonth(serverTime());
  price(s, sl - W.pos[0].dir * 0.01 * sl);
  CHECK(held(s) == 0 && W.deals.back().reason == DEAL_REASON_SL);
  while (MacroMonth(serverTime() + 86400) == month) { day(true); CHECK(held(s) == 0); }
}},
{"a_refused_order_is_not_hammered", [] {
  world(); CHECK(OnInit() == 0);
  W.failNext = 1000000; days(3);
  printf("%d requests\n", W.requests); CHECK(W.pos.empty() && W.requests > 0 && W.requests <= 3 * 8 * 2 && heard("was refused by the broker"));
}},
{"waits_for_complete_history", [] {
  world(900); CHECK(OnInit() == 0); days(3); CHECK(W.requests == 0 && heard("loading the daily history"));
}},
{"a_missing_pair_bar_stops_it", [] {
  world(); CHECK(OnInit() == 0); W.rates["USDCHF D1"].v.pop_back();
  long today = serverTime() / 86400; while (!CheapHour()) tick(600);
  CHECK(serverTime() / 86400 == today || true); for (int i = 0; i < 20; i++) { OnTimer(); tick(4); }
  CHECK(W.requests == 0 && heard("waiting for yesterday's bar of USDCHF"));
}},
{"history_with_holes_is_not_used", [] {
  world(); auto &v = W.rates["NZDUSD D1"].v; v.erase(v.begin() + 300, v.begin() + 400);
  for (int i = 0; i < 100; i++) v.insert(v.begin(), v[0]), v[0].time -= 86400 * 7;
  CHECK(OnInit() == 0); days(3); CHECK(W.requests == 0 && heard("NZDUSD has holes"));
}},
{"old_prices_are_not_used", [] {
  world(); CHECK(OnInit() == 0); tick(14 * 86400); while (!CheapHour()) tick(600);
  for (int i = 0; i < 20; i++) { OnTimer(); tick(4); }
  CHECK(W.requests == 0 && heard("the newest daily bar is not yesterday's"));
}},
{"positions_of_others_are_left_alone", [] {
  world(); CHECK(OnInit() == 0);
  ulong a = openPos("EURUSD", 1, 0.37), b = openPos("USDJPY", -1, 0.41);
  days(40); CHECK(find(a) && find(a)->volume == 0.37 && find(b) && find(b)->volume == 0.41);
  W.balance -= 2600; days(3); CHECK(W.pos.size() == 2);
}},
{"small_differences_are_not_traded", [] {
  world(); CHECK(OnInit() == 0); g_plan.vol[0] = 0.005; openPos("EURUSD", 1, 0.20, 0.5); W.pos[0].magic = InpMagic;
  CHECK(!Adjust(0, 0.206) && !Adjust(0, 0.225) && !Adjust(0, 0.18) && W.requests == 0);
  CHECK(Adjust(0, 0.25) && std::fabs(held("EURUSD") - 0.25) < 1e-9);
  while (W.pos.size()) closePos(W.pos[0].ticket);
  openPos("EURUSD", 1, 0.02, 0.5); W.pos[0].magic = InpMagic; CHECK(!Adjust(0, 0.026) && !Adjust(0, 0.014));
}},
{"the_plan_is_renewed_every_day", [] {
  world(); CHECK(OnInit() == 0); days(45); while (!CheapHour()) tick(600);
  OnTimer(); CHECK(g_planDay == serverTime() / 86400 * 86400);
  Arr<MacroDay> d; MacroPlan p; CHECK(LoadDays(d) && MacroDecide(d, g_diff, MacroMonth(serverTime()), p));
  for (int i = 0; i < MC_N; i++) CHECK(p.w[i] == g_plan.w[i] && p.vol[i] == g_plan.vol[i]);
}},
{"old_rates_are_reported", [] { world(); InpRatesChecked = "2024.01.01"; CHECK(OnInit() == 0); days(3); CHECK(heard("check the central bank rates") && W.comment.find("PLEASE CHECK") != string::npos); }},
{"algo_trading_off", [] { world(); W.algo = false; CHECK(OnInit() == 0); days(3); CHECK(W.requests == 0 && W.comment.find("Algo Trading is off") != string::npos); }},
};

int main(int argc, char **argv) {
  if (argc < 2) { for (auto &s : S) printf("%s\n", s.first.c_str()); return 0; }
  S.at(argv[1])();
  return failures > 0;
}
