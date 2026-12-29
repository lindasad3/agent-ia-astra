// Plays situations against the real RiskGuard.mq5. Each scenario runs in its own process.
#include "terminal.hpp"
#include "guard.inc"
#include <functional>
#include <random>

// US summer time in 2026: 8 March 07:00 UTC to 1 November 06:00 UTC.
inline long nyOffset(long utc) { return utc >= 1772953200 && utc < 1793512800 ? -4 * 3600 : -5 * 3600; }

static int failures = 0;
#define CHECK(x) do { if (!(x)) { failures++; printf("line %d: %s\n", __LINE__, #x); } } while (0)
#define SAME(a, b) CHECK(std::fabs((a) - (b)) < 1e-9)
#define NEAR(a, b) CHECK(std::fabs((a) - (b)) < 0.011)

static void say(const string &s) { W.files[StringFormat("RiskGuard\\in\\%I64d_%05d.txt", TimeLocal(), 1)] = s; }
static bool heard(const string &what) { for (auto &f : W.files) if (f.first.find("\\out\\") != string::npos && f.second.find(what) != string::npos) return true; return false; }
static void hush() { for (auto it = W.files.begin(); it != W.files.end();) it = it->first.find("\\out\\") != string::npos ? W.files.erase(it) : std::next(it); }
static void step() { W.utc += (W.ms / 500) % 2; W.ms += 500; if (W.traded) { W.traded = false; OnTrade(); } OnTimer(); if (W.traded) { W.traded = false; OnTrade(); } }
static void run(int seconds) { for (int i = 0; i < 2 * seconds; i++) step(); }
static double p(double pips) { return pips * 0.0001; }

const long MONDAY = 1782730800;       // Monday 29 June 2026, 11:00 UTC, 07:00 New York

// $25,000 that has fallen to $24,150 some weeks ago: $400 left.
static void account(ENUM_GUARD_MODE mode = MODE_ENFORCE, double lost = 850) {
  InpMode = mode;
  W.syms["EURUSD"] = {1.10000, 0.00010, 0.00001, 100000, 0.01, 0.01, 50, 5, 0, "EUR", false};
  W.syms["USDJPY"] = {150.000, 0.010, 0.001, 100000, 0.01, 0.01, 50, 3, 0, "USD", true};
  W.syms["XAUUSD"] = {2400.00, 0.20, 0.01, 100, 0.01, 0.01, 50, 2, 0, "XAU", false};
  W.utc = MONDAY - 28 * 86400;
  deposit(25000);
  W.utc += 3600;
  if (lost > 0) { addDeal(0, DEAL_ENTRY_IN, 9001, 1, 0, 0, 0); addDeal(1, DEAL_ENTRY_OUT, 9001, 1, -lost, 0, 0); }
  W.next = 10000;
  W.utc = MONDAY;
  W.traded = false;
  CHECK(OnInit() == INIT_SUCCEEDED);
  run(2);
}

static void careless(bool ignoresBlock) {
  for (int seed = 0; seed < 6; seed++) {
    W = World();
    ArrayResize(g_tryTicket, 0); ArrayResize(g_tryAt, 0); ArrayResize(g_noteKey, 0); ArrayResize(g_noteAt, 0);
    account();
    std::mt19937 rng(seed);
    auto u = [&](double a, double b) { return std::uniform_real_distribution<>(a, b)(rng); };
    std::normal_distribution<> z;
    std::vector<string> names = {"EURUSD", "USDJPY", "XAUUSD"};
    double lowest = 1e9, worstDay = 0, wasted = 0;
    int opened = 0, refused = 0;
    for (int i = 0; i < 30000; i++) {
      const string n = names[rng() % 3];
      Sym &s = W.syms[n];
      price(n, NormalizeDouble(s.bid * (1 + 0.00002 * z(rng)), s.digits));
      double a = u(0, 1);
      if (a < 0.02 && W.pos.size() < 6 && (ignoresBlock || g_lastBlock == 0)) {
        int dir = rng() % 2 ? 1 : -1;
        double sl = u(0, 1) < 0.4 ? 0 : NormalizeDouble(s.bid - dir * s.bid * u(0.0003, 0.004), s.digits);
        double lots = std::round(u(0.01, 0.5) * 100) / 100, cost = 0;
        opened++;
        if (g_lastBlock) { refused++; CHECK(OrderCalcProfit(0, n, lots, s.bid, s.bid + s.spread, cost)); wasted += cost + 7 * lots; }
        openPos(n, dir, lots, sl);
      } else if (a < 0.04 && !W.pos.empty()) {
        Pos &q = W.pos[rng() % W.pos.size()];
        q.sl = u(0, 1) < 0.5 ? 0 : NormalizeDouble(q.open - q.dir * q.open * u(0, 0.01), W.syms[q.symbol].digits);
      } else if (a < 0.05 && !W.pos.empty()) closePos(W.pos[rng() % W.pos.size()].ticket);
      if (u(0, 1) < 0.02) W.failNext = 1;
      if (u(0, 1) < 0.003) W.utc += 3 * 3600;
      step();
      W.files.clear();
      double worst = std::min(W.balance, equity());
      lowest = std::min(lowest, worst - std::max(g_facts.floorLevel, g_facts.dailyFloor));
      worstDay = std::max(worstDay, g_facts.dayRef - worst);
      double risk = 0;
      for (auto &q : g_pos.v) if (q.accepted) risk += AcceptedRisk(q.ticket);
      CHECK(risk <= 25.6);
      if (failures) return;
    }
    printf("seed %d: %d trades (%d while blocked, cost %.0f), lowest remaining %.0f, worst day %.0f, balance %.0f\n",
           seed, opened, refused, wasted, lowest, worstDay, W.balance);
    if (!ignoresBlock) { CHECK(lowest > 200); CHECK(worstDay < 80); }
    else CHECK(24150 - W.balance < wasted + 250);
  }
}

static std::map<string, std::function<void()>> S = {
{"starts_with_the_right_numbers", [] {
  account();
  NEAR(GuardRemaining(g_facts), 400);
  int why; NEAR(GuardBudget(g_limits, g_facts, why), 15);
  CHECK(heard("ENFORCING"));
  say("/risk"); run(1);
  CHECK(heard("Remaining drawdown: $400.00 (account closes at $23750.00)"));
  CHECK(heard("Next trade may risk: $15.00 (limit per trade)"));
}},
{"good_trade_is_left_alone", [] {
  account();
  ulong t = openPos("EURUSD", 1, 0.13, W.syms["EURUSD"].bid - p(9));      // 10 pips: 13 + 0.91 + 0.13 slippage
  run(60);
  CHECK(find(t) && find(t)->volume == 0.13);
  CHECK(W.requests == 0);
  NEAR(g_facts.openRisk, 15.21);           // 1 pip of slippage = $1.30
  CHECK(heard("Entry 1.10010, stop 1.09910, target none. Planned risk $15.21 of $15.00 allowed"));
  hush(); price("EURUSD", 1.0991); run(1);
  CHECK(!find(t) && heard("EURUSD closed: -$13.92. Remaining drawdown: $386.08"));
}},
{"oversized_trade_is_reduced", [] {
  account();
  ulong t = openPos("EURUSD", 1, 1.00, W.syms["EURUSD"].bid - p(9));
  run(1);
  CHECK(find(t));
  SAME(find(t)->volume, 0.12);
  CHECK(g_facts.openRisk <= 15.25);
  CHECK(heard("reduced to 0.12 lots"));
  CHECK(W.requests == 1);
}},
{"too_big_for_the_smallest_lot_is_closed", [] {
  account();
  ulong t = openPos("XAUUSD", 1, 0.01, 2380);          // $20 stop = $20 with 0.01 lot
  run(1);
  CHECK(!find(t));
}},
{"missing_stop_gets_one_after_the_grace_time", [] {
  account();
  ulong t = openPos("EURUSD", -1, 0.10);
  run(20);
  CHECK(find(t) && find(t)->sl == 0 && heard("You have 30 seconds"));
  run(20);
  CHECK(find(t) && find(t)->sl > find(t)->open);
  double loss = (find(t)->sl - find(t)->open) * 0.10 * 100000 + 0.7;
  CHECK(loss < 15 && loss > 11);
  CHECK(g_facts.openRisk > 10 && g_facts.openRisk <= 15.25);
}},
{"missing_stop_on_a_huge_trade_is_closed", [] {
  account();
  ulong t = openPos("EURUSD", 1, 1.0);
  run(40);
  CHECK(!find(t));
}},
{"missing_stop_already_losing_is_closed_at_once", [] {
  account();
  ulong t = openPos("EURUSD", 1, 0.5);
  run(2);
  price("EURUSD", 1.10000 - p(4));
  run(4);
  CHECK(!find(t) && W.balance > 24150 - 35);
}},
{"missing_stop_the_broker_would_refuse_means_close", [] {
  account();
  W.syms["EURUSD"].stopsLevel = 300;                          // stops must be 30 pips away
  ulong t = openPos("EURUSD", 1, 0.10);
  run(40);
  CHECK(!find(t));
}},
{"history_that_vanishes_for_a_moment_keeps_the_known_floor", [] {
  account(MODE_ENFORCE, 0);
  addDeal(0, DEAL_ENTRY_IN, 1, 1, 0, 0, 0); addDeal(1, DEAL_ENTRY_OUT, 1, 1, 600, 0, 0);
  addDeal(0, DEAL_ENTRY_IN, 2, 1, 0, 0, 0); addDeal(1, DEAL_ENTRY_OUT, 2, 1, -300, 0, 0);
  run(1);
  NEAR(g_facts.floorLevel, 24350);
  W.hiddenDeals = (int)W.deals.size() - 1; W.traded = true; run(2);
  NEAR(g_facts.floorLevel, 24350);
}},
{"your_own_stop_within_the_grace_time_is_used", [] {
  account();
  ulong t = openPos("EURUSD", 1, 0.10);
  run(10);
  find(t)->sl = 1.10000 - p(8);
  run(60);
  CHECK(find(t) && W.requests == 0);
  NEAR(find(t)->sl, 1.0992);
}},
{"widened_or_removed_stop_is_put_back", [] {
  account();
  ulong t = openPos("EURUSD", 1, 0.10, 1.0990);
  run(2);
  find(t)->sl = 1.0950; run(1);
  CHECK(std::fabs(find(t)->sl - 1.0990) < 1e-9 && heard("moved further away"));
  run(5);
  find(t)->sl = 0; run(1);
  CHECK(std::fabs(find(t)->sl - 1.0990) < 1e-9 && heard("was removed"));
}},
{"tightened_stop_becomes_the_new_minimum", [] {
  account();
  ulong t = openPos("EURUSD", 1, 0.10, 1.0990);
  run(2);
  price("EURUSD", 1.1030);
  find(t)->sl = 1.1010; run(1);
  NEAR(g_facts.openRisk, 0);
  find(t)->sl = 1.0990; run(1);
  CHECK(std::fabs(find(t)->sl - 1.1010) < 1e-9);
}},
{"removed_stop_with_price_already_past_it_closes", [] {
  account();
  ulong t = openPos("EURUSD", 1, 0.10, 1.0990);
  run(2);
  find(t)->sl = 0;
  price("EURUSD", 1.0985);
  run(1);
  CHECK(!find(t));
}},
{"take_profit_survives_a_restored_stop", [] {
  account();
  ulong t = openPos("EURUSD", 1, 0.10, 1.0990, 1.1040);
  run(2);
  find(t)->sl = 1.0950; run(1);
  CHECK(find(t)->tp == 1.1040);
}},
{"combined_risk_is_capped", [] {
  account();
  openPos("EURUSD", 1, 0.10, 1.0990);
  run(1);
  ulong b = openPos("XAUUSD", 1, 0.02, 2395);                 // about $10.9
  run(1);
  CHECK(find(b));
  ulong c = openPos("USDJPY", 1, 0.10, 149.90);               // only a few dollars are left
  run(4);
  CHECK(!find(c) || find(c)->volume <= 0.02);
  CHECK(g_facts.openRisk <= 25.25);
}},
{"adding_to_a_loser_is_refused", [] {
  account();
  ulong a = openPos("EURUSD", 1, 0.05, 1.0990);
  run(1);
  price("EURUSD", 1.0995);
  ulong b = openPos("EURUSD", 1, 0.05, 1.0990);
  run(1);
  CHECK(find(a) && !find(b) && heard("adds to a losing position"));
}},
{"two_losses_stop_the_day_and_the_next_day_starts_fresh", [] {
  account();
  for (int i = 0; i < 2; i++) { ulong t = openPos("EURUSD", 1, 0.05, 1.0990); run(2); closePos(t); run(2); }
  CHECK(heard("NEW TRADES BLOCKED: too many losses in a row"));
  ulong t = openPos("EURUSD", 1, 0.05, 1.0990);
  run(1);
  CHECK(!find(t));
  W.utc = MONDAY + 10 * 3600 - 1;                             // 17:00 New York
  run(5);
  CHECK(heard("New trades are allowed again"));
  t = openPos("EURUSD", 1, 0.05, 1.0990);
  run(60);
  CHECK(find(t));
}},
{"a_partly_closed_winner_that_ends_positive_is_no_loss", [] {
  account();
  ulong t = openPos("EURUSD", 1, 0.10, 1.0990);
  run(1);
  price("EURUSD", 1.1020); closeAt(t, 0.05, 1.1020); run(1);
  price("EURUSD", 1.1000); closePos(t); run(1);
  CHECK(g_losses == 0);
}},
{"daily_loss_limit_closes_everything", [] {
  account();
  ulong a = openPos("EURUSD", 1, 0.10, 1.0990);
  ulong b = openPos("XAUUSD", 1, 0.02, 2395);
  W.orders.push_back({555});
  run(1);
  CHECK(find(a) && find(b) && W.orders.size() == 1);
  find(a)->sl = find(b)->sl = 0;                              // pretend the broker lost both stops...
  W.failNext = 0;
  W.syms["XAUUSD"].bid = 2370;                                // ...while the market jumps
  run(4);
  CHECK(W.pos.empty() && W.orders.empty());
  CHECK(heard("daily loss limit"));
}},
{"lockdown_closes_and_blocks", [] {
  account(MODE_ENFORCE, 1005);                                // $245 left
  CHECK(heard("NEW TRADES BLOCKED: lockdown"));
  ulong t = openPos("EURUSD", 1, 0.01, 1.0999);
  run(1);
  CHECK(!find(t));
}},
{"three_day_limit_counts_earlier_days", [] {
  account(MODE_ENFORCE, 0);                                   // full $1,250 left
  W.utc = MONDAY; addDeal(0, DEAL_ENTRY_IN, 1, 1, 0, 0, 0); addDeal(1, DEAL_ENTRY_OUT, 1, 1, -70, 0, 0);
  run(1);
  W.utc = MONDAY + 86400; run(1);
  addDeal(0, DEAL_ENTRY_IN, 2, 1, 0, 0, 0); addDeal(1, DEAL_ENTRY_OUT, 2, 1, -75, 0, 0);
  run(1);
  W.utc = MONDAY + 2 * 86400; run(1);
  int why; NEAR(GuardBudget(g_limits, g_facts, why), 5);
  CHECK(why == R_THREE_DAY);
  W.utc = MONDAY + 3 * 86400; run(1);                         // Monday's loss no longer counts
  NEAR(GuardBudget(g_limits, g_facts, why), 20);
}},
{"profit_day_stops_new_trades", [] {
  account();
  addDeal(0, DEAL_ENTRY_IN, 1, 1, 0, 0, 0); addDeal(1, DEAL_ENTRY_OUT, 1, 1, 130, 0, 0);
  run(1);
  CHECK(heard("today already counts towards a payout"));
  ulong t = openPos("EURUSD", 1, 0.05, 1.0990); run(1);
  CHECK(!find(t));
  say("/payout"); run(1);
  CHECK(heard("Days of $125 or more: 1 of 5"));
}},
{"floor_follows_the_highest_balance", [] {
  account(MODE_ENFORCE, 0);
  addDeal(0, DEAL_ENTRY_IN, 1, 1, 0, 0, 0); addDeal(1, DEAL_ENTRY_OUT, 1, 1, 600, 0, 0);
  addDeal(0, DEAL_ENTRY_IN, 2, 1, 0, 0, 0); addDeal(1, DEAL_ENTRY_OUT, 2, 1, -300, 0, 0);
  run(1);
  NEAR(g_facts.floorLevel, 24350);
  deposit(-300); run(1);                                      // payout: the drawdown starts again
  NEAR(g_facts.floorLevel, 23750);
}},
{"rollover_uses_equity_when_it_is_higher", [] {
  account(MODE_ENFORCE, 0);
  ulong t = openPos("EURUSD", 1, 0.10, 1.0990);
  run(1);
  price("EURUSD", 1.1040); find(t)->sl = 1.1030; run(1);
  W.utc = MONDAY + 10 * 3600 - 1; run(3);
  NEAR(g_facts.dayRef, 25000 - 0.35 + 39);
  OnDeinit(0); CHECK(OnInit() == 0); run(2);                  // and it survives a restart
  NEAR(g_facts.dayRef, 25000 - 0.35 + 39);
}},
{"partly_closed_trade_is_closed_before_rollover", [] {
  account();
  ulong a = openPos("EURUSD", 1, 0.10, 1.0990), b = 0;
  run(1);
  closeAt(a, 0.05, 1.1000);
  b = openPos("XAUUSD", 1, 0.01, 2396);
  W.utc = MONDAY + 9 * 3600 + 30 * 60; run(1);                // 16:30
  CHECK(find(a) && heard("must be fully closed before 17:00"));
  W.utc = MONDAY + 9 * 3600 + 46 * 60; run(1);                // 16:46
  CHECK(!find(a) && find(b));
}},
{"refused_orders_are_tried_again", [] {
  account();
  W.failNext = 2;
  ulong t = openPos("EURUSD", 1, 1.0, 1.0990);
  run(1);
  CHECK(find(t)->volume == 1.0 && heard("PROBLEM") && W.requests == 1);
  run(8);
  SAME(find(t)->volume, 0.11);
  CHECK(W.requests == 3);
}},
{"algo_trading_off_is_reported", [] {
  account();
  W.algo = false;
  ulong t = openPos("EURUSD", 1, 1.0, 1.0990);
  run(2);
  CHECK(find(t) && heard("Algo Trading is switched off"));
  W.algo = true; run(4);
  SAME(find(t)->volume, 0.11);
}},
{"alert_only_changes_nothing", [] {
  account(MODE_ALERT_ONLY);
  ulong a = openPos("EURUSD", 1, 1.0, 1.0990);
  run(2);
  ulong b = openPos("XAUUSD", 1, 0.5);
  W.orders.push_back({555});
  run(60);
  price("EURUSD", 1.0995); find(a)->sl = 1.0900;
  run(60);
  CHECK(W.requests == 0 && find(a)->volume == 1.0 && find(b)->sl == 0 && W.orders.size() == 1);
  CHECK(heard("I WOULD REDUCE IT TO 0.11 LOTS") && heard("I WOULD CLOSE this now"));
}},
{"restart_remembers_the_agreed_stop", [] {
  account();
  ulong t = openPos("EURUSD", 1, 0.10, 1.0990);
  run(2);
  OnDeinit(0);
  find(t)->sl = 1.0900;
  CHECK(OnInit() == 0);
  run(2);
  CHECK(std::fabs(find(t)->sl - 1.0990) < 1e-9);
}},
{"history_that_lags_does_not_blind_the_guard", [] {
  account();
  ulong t = openPos("EURUSD", 1, 0.10, 1.0990);
  run(2);
  addDeal(0, DEAL_ENTRY_IN, 1, 1, 0, 0, -1); W.hiddenDeals = 1;
  find(t)->sl = 1.0900; run(1);
  CHECK(std::fabs(find(t)->sl - 1.0990) < 1e-9);              // still protected
  ulong b = openPos("XAUUSD", 1, 0.05, 2380); W.hiddenDeals = 2; run(1);
  CHECK(find(b)->volume == 0.05);                             // but no new decision yet
  W.hiddenDeals = 0; run(4);
  CHECK(!find(b) || find(b)->volume < 0.05);
}},
{"incomplete_history_refuses_new_trades_until_told_the_floor", [] {
  W.hiddenOld = 1;                                            // the deposit is not shown
  account();
  run(40);
  CHECK(heard("does not add up"));
  ulong t = openPos("EURUSD", 1, 0.05, 1.0990); run(2);
  CHECK(!find(t));
  InpFloorOverride = 23750;
  OnDeinit(0); OnInit(); run(40);
  NEAR(GuardRemaining(g_facts), W.balance - 23750);
  t = openPos("EURUSD", 1, 0.05, 1.0990); run(2);
  CHECK(find(t));
}},
{"credit_does_not_hide_losses", [] {
  W.credit = 5000;
  account();
  ulong t = openPos("EURUSD", 1, 0.10, 1.0990); run(1);
  W.syms["EURUSD"].bid = 1.0992; run(1);
  NEAR(GuardRemaining(g_facts), 400 - 0.35 - 9);
  CHECK(find(t));
}},
{"offline_is_reported_and_nothing_is_sent", [] {
  account();
  openPos("EURUSD", 1, 5.0);
  W.connected = false; W.traded = false;
  run(60);
  CHECK(W.requests == 0 && heard("not connected"));
}},
{"pause_blocks_new_trades_and_resume_keeps_limits", [] {
  account();
  ulong a = openPos("EURUSD", 1, 0.05, 1.0990); run(1);
  say("/pause"); run(1);
  ulong b = openPos("XAUUSD", 1, 0.01, 2396); run(1);
  CHECK(find(a) && !find(b));
  say("/resume"); run(4);
  ulong c = openPos("EURUSD", -1, 5.0, 1.1010); run(1);
  CHECK(!find(c) || find(c)->volume < 0.2);
}},
{"resume_cannot_lift_a_limit", [] {
  account(MODE_ENFORCE, 1005);
  say("/resume"); run(1);
  ulong t = openPos("EURUSD", 1, 0.01, 1.0999); run(1);
  CHECK(!find(t));
}},
{"close_all_needs_a_yes", [] {
  account();
  ulong a = openPos("EURUSD", 1, 0.05, 1.0990); W.orders.push_back({555}); run(1);
  say("/closeall"); run(1);
  CHECK(find(a) && heard("To confirm"));
  say("/closeall yes"); run(3);
  CHECK(W.pos.empty() && W.orders.empty());
  run(4);
  ulong b = openPos("XAUUSD", 1, 0.01, 2396); run(3);         // and it ends there
  CHECK(find(b));
}},
{"old_commands_are_not_run", [] {
  account();
  ulong a = openPos("EURUSD", 1, 0.05, 1.0990); run(1);
  W.files[StringFormat("RiskGuard\\in\\%I64d_00001.txt", TimeLocal() - 600)] = "/closeall yes";
  run(3);
  CHECK(find(a) && heard("Ignored, sent too long ago"));
}},
{"size_answers", [] {
  account();
  say("/size eurusd 10"); run(1);
  CHECK(heard("EURUSD with a stop of 10.0 pips: at most 0.12 lots"));
  say("/size XAUUSD 5"); run(1);
  CHECK(heard("XAUUSD with a stop of 5.0 in price: at most 0.02 lots"));
  say("/size XAUUSD 40"); run(1);
  CHECK(heard("NO TRADE"));
  say("/size NOPE 5"); run(1);
  CHECK(heard("do not know the symbol"));
  say("/size eurusd"); run(1);
  CHECK(heard("Commands:"));
}},
{"netting_account_is_reduced_the_other_way", [] {
  W.hedging = false;
  account();
  ulong t = openPos("EURUSD", 1, 1.0, 1.0990); run(1);
  SAME(find(t)->volume, 0.11);
  price("EURUSD", 1.0996);
  run(3);
  find(t)->volume = 0.30; run(1);                             // enlarged while losing
  SAME(find(t)->volume, 0.11);
  CHECK(heard("enlarged while losing"));
}},
{"wrong_tiers_do_not_start", [] {
  InpTier4Risk = 50;
  CHECK(OnInit() == INIT_PARAMETERS_INCORRECT);
}},
// Thousands of careless actions by someone who at least stops when told "blocked".
{"careless_trader", [] { careless(false); }},
// The same person ignoring the block. The guard can only close a trade after it was opened, so
// each one still costs its spread and commission. This shows that nothing else leaks.
{"careless_trader_who_ignores_the_block", [] { careless(true); }},
};

int main(int argc, char **argv) {
  if (argc < 2) { for (auto &s : S) printf("%s\n", s.first.c_str()); return 0; }
  S.at(argv[1])();
  if (failures) for (auto &f : W.files) printf("  %s\n", f.second.c_str());
  return failures > 0;
}
