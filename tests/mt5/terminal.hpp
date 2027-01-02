// A small imitation of the MT5 terminal and broker: only what the two programs use.
// It is a model written from the MQL5 documentation, not MT5 itself.
#pragma once
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <map>
#include <string>
#include <vector>
#define __MOCK__ 1

using std::string;
#define ulong unsigned long long      // the C library has its own `ulong`
typedef unsigned int uint;
typedef unsigned short ushort;
typedef long datetime;

template <class T> struct Arr {
  std::vector<T> v;
  T &operator[](long i) { if (i < 0 || i >= (long)v.size()) { printf("array out of range\n"); abort(); } return v[i]; }
  const T &operator[](long i) const { return const_cast<Arr *>(this)->operator[](i); }
};
template <class T> int ArraySize(const Arr<T> &a) { return (int)a.v.size(); }
template <class T> int ArrayResize(Arr<T> &a, int n, int = 0) { a.v.resize(n); return n; }

enum { INVALID_HANDLE = -1, WHOLE_ARRAY = -1, CP_UTF8 = 65001 };
enum { FILE_READ = 1, FILE_WRITE = 2, FILE_TXT = 4, FILE_ANSI = 8, FILE_REWRITE = 16 };
enum { INIT_SUCCEEDED, INIT_FAILED, INIT_PARAMETERS_INCORRECT };
enum { TIME_DATE = 1, TIME_MINUTES = 2 };
enum { ACCOUNT_CURRENCY };
enum { ACCOUNT_TRADE_MODE_DEMO, ACCOUNT_TRADE_MODE_CONTEST, ACCOUNT_TRADE_MODE_REAL };
enum { DEAL_REASON_CLIENT, DEAL_REASON_EXPERT, DEAL_REASON_SL };
enum AccI { ACCOUNT_TRADE_MODE, ACCOUNT_LOGIN, ACCOUNT_MARGIN_MODE, ACCOUNT_TRADE_ALLOWED, ACCOUNT_TRADE_EXPERT };
enum AccD { ACCOUNT_BALANCE, ACCOUNT_EQUITY, ACCOUNT_CREDIT };
enum { ACCOUNT_MARGIN_MODE_RETAIL_NETTING = 0, ACCOUNT_MARGIN_MODE_RETAIL_HEDGING = 2 };
enum TermI { TERMINAL_TRADE_ALLOWED, TERMINAL_CONNECTED };
enum { MQL_TRADE_ALLOWED };
enum { PERIOD_H1, PERIOD_D1, CALENDAR_IMPORTANCE_HIGH = 3 };
enum PosI { POSITION_MAGIC, POSITION_IDENTIFIER, POSITION_TYPE, POSITION_TIME };
enum PosD { POSITION_VOLUME, POSITION_PRICE_OPEN, POSITION_SL, POSITION_TP, POSITION_PROFIT, POSITION_SWAP };
enum PosS { POSITION_SYMBOL };
enum { POSITION_TYPE_BUY, POSITION_TYPE_SELL };
enum OrdT { ORDER_TYPE_BUY, ORDER_TYPE_SELL };
enum DealI { DEAL_REASON, DEAL_MAGIC, DEAL_TYPE, DEAL_TIME, DEAL_POSITION_ID, DEAL_ENTRY };
enum { DEAL_SYMBOL };
enum DealD { DEAL_PROFIT, DEAL_SWAP, DEAL_COMMISSION, DEAL_FEE, DEAL_VOLUME };
enum { DEAL_TYPE_BUY, DEAL_TYPE_SELL, DEAL_TYPE_BALANCE, DEAL_TYPE_CREDIT };
enum { DEAL_ENTRY_IN, DEAL_ENTRY_OUT, DEAL_ENTRY_INOUT, DEAL_ENTRY_OUT_BY };
enum SymD { SYMBOL_ASK, SYMBOL_BID, SYMBOL_POINT, SYMBOL_TRADE_TICK_SIZE, SYMBOL_VOLUME_STEP, SYMBOL_VOLUME_MIN, SYMBOL_VOLUME_MAX, SYMBOL_TRADE_CONTRACT_SIZE };
enum SymI { SYMBOL_DIGITS, SYMBOL_TRADE_STOPS_LEVEL };
enum { SYMBOL_CURRENCY_BASE, SYMBOL_CURRENCY_PROFIT };
struct MqlRates { long time; double open, high, low, close; int spread; };
struct MqlCalendarValue { ulong event_id; long time; string currency; };
struct MqlCalendarEvent { int importance; };
enum { TRADE_RETCODE_PLACED = 10008, TRADE_RETCODE_DONE = 10009, TRADE_RETCODE_DONE_PARTIAL = 10010, TRADE_RETCODE_NO_CHANGES = 10025 };

template <class A, class B> auto MathMax(A a, B b) { std::common_type_t<A, B> x = a, y = b; return x > y ? x : y; }
template <class A, class B> auto MathMin(A a, B b) { std::common_type_t<A, B> x = a, y = b; return x < y ? x : y; }
inline double MathFloor(double x) { return std::floor(x); }
inline double MathRound(double x) { return std::round(x); }
inline double MathSqrt(double x) { return std::sqrt(x); }
inline double MathPow(double x, double y) { return std::pow(x, y); }
inline double MathLog(double x) { return std::log(x); }
inline double MathAbs(double x) { return std::fabs(x); }
inline double NormalizeDouble(double x, int d) { double k = std::pow(10, d); return std::round(x * k) / k; }

// --- strings
inline const char *raw(const string &s) { return s.c_str(); }
template <class T> T raw(T x) { return x; }
template <class... A> string StringFormat(string f, A... a) {
  for (size_t i; (i = f.find("I64")) != string::npos;) f.replace(i, 3, "ll");
  char b[8192];
  snprintf(b, sizeof b, f.c_str(), raw(a)...);
  return b;
}
inline string IntegerToString(long x) { return std::to_string(x); }
inline string DoubleToString(double x, int d) { return StringFormat("%.*f", d, x); }
inline double StringToDouble(const string &s) { return atof(s.c_str()); }
inline long StringToInteger(const string &s) { return atol(s.c_str()); }
inline int StringLen(const string &s) { return (int)s.size(); }
inline int StringFind(const string &s, const string &w, int from = 0) { size_t p = s.find(w, from); return p == string::npos ? -1 : (int)p; }
inline string StringSubstr(const string &s, int from, int n = -1) { return from >= (int)s.size() ? "" : s.substr(from, n < 0 ? string::npos : n); }
inline int StringCompare(const string &a, const string &b) { return a.compare(b); }
inline ushort StringGetCharacter(const string &s, int i) { return (unsigned char)s[i]; }
inline int StringReplace(string &s, const string &a, const string &b) { int n = 0; for (size_t p = 0; (p = s.find(a, p)) != string::npos; p += b.size(), n++) s.replace(p, a.size(), b); return n; }
inline void StringToUpper(string &s) { for (char &c : s) c = toupper(c); }
inline void StringToLower(string &s) { for (char &c : s) c = tolower(c); }
inline void StringTrimLeft(string &s) { s.erase(0, s.find_first_not_of(" \t\r\n")); }
inline void StringTrimRight(string &s) { s.erase(s.find_last_not_of(" \t\r\n") + 1); }
inline int StringSplit(const string &s, char sep, Arr<string> &out) {
  out.v.clear();
  size_t a = 0, b;
  while ((b = s.find(sep, a)) != string::npos) { out.v.push_back(s.substr(a, b - a)); a = b + 1; }
  out.v.push_back(s.substr(a));
  return (int)out.v.size();
}
inline int StringToCharArray(const string &s, Arr<char> &a, int, int, uint) { a.v.assign(s.begin(), s.end()); a.v.push_back(0); return (int)a.v.size(); }
inline string CharArrayToString(const Arr<char> &a, int, int, uint) { return string(a.v.begin(), a.v.end()); }

// --- the simulated world
struct Sym { double bid, spread, point, contract, step, min, max; int digits, stopsLevel; string base; bool yen; };
struct Pos { ulong ticket; long id; string symbol; int dir; double volume, open, sl, tp, swap; long time; long magic = 0; string note = ""; };
struct Deal { ulong ticket; int type, entry; long time, id; double volume, profit, swap, commission; string symbol; long magic = 0; int reason = 0; };
struct Order { ulong ticket; };

struct World {
  long utc = 0;
  ulong ms = 1000;
  std::map<string, Sym> syms;
  std::vector<Pos> pos;
  std::vector<Deal> deals;
  std::vector<Order> orders;
  std::map<string, Arr<MqlRates>> rates;      // closed one-hour bars
  std::vector<MqlCalendarValue> news;
  std::map<string, double> gv;
  std::map<string, string> files;
  double credit = 0, balance = 0;
  ulong next = 1;
  int tradeMode = ACCOUNT_TRADE_MODE_DEMO;
  bool connected = true, algo = true, hedging = true, traded = false;
  int hiddenDeals = 0;               // newest deals the terminal has not received yet
  int hiddenOld = 0;                 // oldest deals it does not show at all
  int failNext = 0;                  // that many trade requests are refused
  int requests = 0;
  size_t sel = 0;
  string comment;
  std::vector<string> printed;
  // Telegram
  std::vector<string> sent, urls;
  std::vector<string> updates;
  int httpStatus = 200;
} W;

inline long nyOffset(long utc);        // from the zoneinfo table in scenarios.cpp
inline double floating(const Pos &p) {
  const Sym &s = W.syms[p.symbol];
  double exit = p.dir > 0 ? s.bid : s.bid + s.spread;
  double x = p.dir * (exit - p.open) * p.volume * s.contract;
  return s.yen ? x / exit : x;
}
inline double round2(double x) { return std::round(x * 100) / 100; }
inline double equity() { double e = W.balance + W.credit; for (auto &p : W.pos) e += round2(floating(p)) + p.swap; return e; }
inline long serverTime() { return W.utc + nyOffset(W.utc) + 7 * 3600; }
inline void addDeal(int type, int entry, long id, double vol, double profit, double swap, double comm, string sym = "") {
  W.deals.push_back({W.next++, type, entry, serverTime(), id, vol, round2(profit), swap, round2(comm), sym});
  W.balance = round2(W.balance + round2(profit) + swap + round2(comm));
  W.traded = true;
}
inline void deposit(double x) { addDeal(DEAL_TYPE_BALANCE, DEAL_ENTRY_IN, 0, 0, x, 0, 0); }
inline ulong openPos(const string &sym, int dir, double vol, double sl = 0, double tp = 0) {
  const Sym &s = W.syms[sym];
  double price = dir > 0 ? s.bid + s.spread : s.bid;
  addDeal(dir > 0 ? DEAL_TYPE_BUY : DEAL_TYPE_SELL, DEAL_ENTRY_IN, (long)W.next + 1, vol, 0, 0, -3.5 * vol, sym);
  long id = W.deals.back().id;
  W.pos.push_back({(ulong)id, id, sym, dir, vol, price, sl, tp, 0, serverTime()});
  W.next = id + 1;
  return id;
}
inline Pos *find(ulong t) { for (auto &p : W.pos) if (p.ticket == t) return &p; return nullptr; }
inline void closeAt(ulong t, double vol, double price) {
  Pos *p = find(t);
  const Sym &s = W.syms[p->symbol];
  double x = p->dir * (price - p->open) * vol * s.contract;
  if (s.yen) x /= price;
  addDeal(p->dir > 0 ? DEAL_TYPE_SELL : DEAL_TYPE_BUY, DEAL_ENTRY_OUT, p->id, vol, x, 0, -3.5 * vol, p->symbol);
  p->volume = std::round((p->volume - vol) * 1e8) / 1e8;
  if (p->volume < 1e-9) W.pos.erase(W.pos.begin() + (p - &W.pos[0]));
}
inline double exitPrice(const Pos &p) { const Sym &s = W.syms[p.symbol]; return p.dir > 0 ? s.bid : s.bid + s.spread; }
inline void closePos(ulong t) { Pos *p = find(t); closeAt(t, p->volume, exitPrice(*p)); }
// New price; stops fill at the new price, so a jump is a gap.
inline void price(const string &sym, double bid) {
  W.syms[sym].bid = bid;
  for (size_t i = 0; i < W.pos.size();) {
    Pos p = W.pos[i];
    double x = exitPrice(p);
    if (p.symbol == sym && ((p.sl > 0 && p.dir * (x - p.sl) <= 1e-9) || (p.tp > 0 && p.dir * (x - p.tp) >= -1e-9)))
      { closeAt(p.ticket, p.volume, x); W.deals.back().reason = p.sl > 0 && p.dir * (x - p.sl) <= 1e-9 ? DEAL_REASON_SL : 0; }
    else
      i++;
  }
}

// --- terminal functions
inline long TimeGMT() { return W.utc; }
inline long TimeLocal() { return W.utc + 3600; }
inline long TimeTradeServer() { return serverTime(); }
inline ulong GetTickCount64() { return W.ms; }
inline string TimeToString(long t, int) { return std::to_string(t); }
template <class... A> void Print(A... a) { string s; ((s += [](auto x) { if constexpr (std::is_arithmetic_v<decltype(x)>) return std::to_string(x); else return string(x); }(a)), ...); W.printed.push_back(s); }
template <class... A> string joined(A... a) { string s; ((s += [](auto x) { if constexpr (std::is_arithmetic_v<decltype(x)>) return std::to_string(x); else return string(x); }(a)), ...); return s; }
template <class... A> void Comment(A... a) { W.comment = joined(a...); }
template <class... A> void Alert(A... a) { W.printed.push_back(joined(a...)); }
inline bool EventSetTimer(int) { return true; }
inline bool EventSetMillisecondTimer(int) { return true; }
inline void EventKillTimer() {}
inline void ResetLastError() {}
inline int GetLastError() { return 4014; }
inline long TerminalInfoInteger(TermI p) { return p == TERMINAL_CONNECTED ? W.connected : W.algo; }
inline long MQLInfoInteger(int) { return W.algo; }
inline long AccountInfoInteger(AccI p) { return p == ACCOUNT_TRADE_MODE ? W.tradeMode : p == ACCOUNT_LOGIN ? 777 : p == ACCOUNT_MARGIN_MODE ? (W.hedging ? 2 : 0) : 1; }
inline string AccountInfoString(int) { return "USD"; }
inline double AccountInfoDouble(AccD p) { return p == ACCOUNT_BALANCE ? W.balance : p == ACCOUNT_CREDIT ? W.credit : equity(); }
inline bool GlobalVariableCheck(const string &k) { return W.gv.count(k); }
inline double GlobalVariableGet(const string &k) { return W.gv.count(k) ? W.gv[k] : 0; }
inline void GlobalVariableSet(const string &k, double v) { if (k.size() > 63) { printf("name too long\n"); abort(); } W.gv[k] = v; }
inline void GlobalVariableDel(const string &k) { W.gv.erase(k); }
inline void GlobalVariablesFlush() {}
inline int GlobalVariablesTotal() { return (int)W.gv.size(); }
inline string GlobalVariableName(int i) { auto it = W.gv.begin(); std::advance(it, i); return it->first; }

inline int PositionsTotal() { return (int)W.pos.size(); }
inline ulong PositionGetTicket(int i) { W.sel = i; return W.pos[i].ticket; }
inline long PositionGetInteger(PosI p) { Pos &x = W.pos[W.sel]; return p == POSITION_MAGIC ? x.magic : p == POSITION_IDENTIFIER ? x.id : p == POSITION_TYPE ? (x.dir > 0 ? 0 : 1) : x.time; }
inline string PositionGetString(PosS) { return W.pos[W.sel].symbol; }
inline double PositionGetDouble(PosD p) {
  Pos &x = W.pos[W.sel];
  switch (p) { case POSITION_VOLUME: return x.volume; case POSITION_PRICE_OPEN: return x.open; case POSITION_SL: return x.sl; case POSITION_TP: return x.tp; case POSITION_PROFIT: return round2(floating(x)); default: return x.swap; }
}
inline int OrdersTotal() { return (int)W.orders.size(); }
inline ulong OrderGetTicket(int i) { return W.orders[i].ticket; }

inline bool HistorySelect(long, long) { return true; }
inline int HistoryDealsTotal() { return std::max(0, (int)W.deals.size() - W.hiddenDeals - W.hiddenOld); }
inline ulong HistoryDealGetTicket(int i) { return W.deals[i + W.hiddenOld].ticket; }
inline const Deal &dealOf(ulong t) { for (auto &d : W.deals) if (d.ticket == t) return d; abort(); }
inline long HistoryDealGetInteger(ulong t, DealI p) { const Deal &d = dealOf(t); return p == DEAL_REASON ? d.reason : p == DEAL_MAGIC ? d.magic : p == DEAL_TYPE ? d.type : p == DEAL_TIME ? d.time : p == DEAL_ENTRY ? d.entry : d.id; }
inline string HistoryDealGetString(ulong t, int) { return dealOf(t).symbol; }
inline double HistoryDealGetDouble(ulong t, DealD p) { const Deal &d = dealOf(t); return p == DEAL_PROFIT ? d.profit : p == DEAL_SWAP ? d.swap : p == DEAL_COMMISSION ? d.commission : p == DEAL_VOLUME ? d.volume : 0; }

inline double SymbolInfoDouble(const string &n, SymD p) {
  const Sym &s = W.syms[n];
  switch (p) { case SYMBOL_ASK: return s.bid + s.spread; case SYMBOL_BID: return s.bid; case SYMBOL_POINT: case SYMBOL_TRADE_TICK_SIZE: return s.point; case SYMBOL_VOLUME_STEP: return s.step; case SYMBOL_VOLUME_MIN: return s.min; case SYMBOL_TRADE_CONTRACT_SIZE: return s.contract; default: return s.max; }
}
inline long SymbolInfoInteger(const string &n, SymI p) { return p == SYMBOL_DIGITS ? W.syms[n].digits : W.syms[n].stopsLevel; }
inline string SymbolInfoString(const string &n, int p) { return p == SYMBOL_CURRENCY_PROFIT ? (W.syms[n].yen ? "JPY" : "USD") : W.syms[n].base; }
inline int SymbolsTotal(bool) { return (int)W.syms.size(); }
inline string SymbolName(int i, bool) { auto it = W.syms.begin(); std::advance(it, i); return it->first; }
inline bool SymbolSelect(const string &, bool) { return true; }
inline bool OrderCalcProfit(int type, const string &n, double vol, double a, double b, double &out) {
  if (!W.syms.count(n)) return false;
  const Sym &s = W.syms[n];
  out = (type == ORDER_TYPE_BUY ? 1 : -1) * (b - a) * vol * s.contract;
  if (s.yen) out /= b;
  out = round2(out);
  return true;
}
static string _Symbol = "EURUSD";

inline int CopyRates(const string &s, int frame, int, int count, Arr<MqlRates> &out) {
  auto &v = W.rates[frame == PERIOD_D1 ? s + " D1" : s].v;
  out.v.assign(v.size() > (size_t)count ? v.end() - count : v.begin(), v.end());
  return (int)out.v.size();
}
inline bool CalendarValueHistory(Arr<MqlCalendarValue> &out, long from, long to, const char *, const string &currency) {
  out.v.clear();
  for (auto &n : W.news) if (n.time >= from && n.time <= to && n.currency == currency) out.v.push_back(n);
  return true;
}
inline bool CalendarEventById(ulong id, MqlCalendarEvent &e) { e.importance = (int)id; return true; }

// --- files, in memory
struct Handle { string name, buf; size_t at; bool write; };
static std::vector<Handle> H;
inline bool FolderCreate(const string &) { return true; }
inline bool FileIsExist(const string &n) { return W.files.count(n); }
inline int FileOpen(const string &n, int flags, char, uint) { bool w = flags & FILE_WRITE; if (!w && !W.files.count(n)) return -1; H.push_back({n, w ? "" : W.files[n], 0, w}); return (int)H.size() - 1; }
inline uint FileWriteString(int h, const string &s) { H[h].buf += s; return s.size(); }
inline bool FileIsEnding(int h) { return H[h].at >= H[h].buf.size(); }
inline string FileReadString(int h) { size_t e = H[h].buf.find('\n', H[h].at); if (e == string::npos) e = H[h].buf.size(); string s = H[h].buf.substr(H[h].at, e - H[h].at); H[h].at = e + 1; return s; }
inline void FileClose(int h) { if (H[h].write) W.files[H[h].name] = H[h].buf; }
inline bool FileMove(const string &a, int, const string &b, int) { W.files[b] = W.files[a]; W.files.erase(a); return true; }
inline bool FileDelete(const string &n) { return W.files.erase(n) > 0; }
static std::vector<string> F; static size_t Fi;
inline long FileFindFirst(const string &pattern, string &name) {
  string dir = pattern.substr(0, pattern.find('*')), ext = pattern.substr(pattern.find('*') + 1);
  F.clear(); Fi = 0;
  for (auto &f : W.files) if (f.first.rfind(dir, 0) == 0 && f.first.size() > ext.size() && f.first.substr(f.first.size() - ext.size()) == ext) F.push_back(f.first.substr(dir.size()));
  std::reverse(F.begin(), F.end());      // MT5 promises no order
  if (F.empty()) return -1;
  name = F[0];
  return 1;
}
inline bool FileFindNext(long, string &name) { if (++Fi >= F.size()) return false; name = F[Fi]; return true; }
inline void FileFindClose(long) {}

// --- trading
struct CTrade {
  uint code = 0;
  bool allowed() { W.requests++; if (!W.algo) { code = 10027; return false; } if (W.failNext > 0) { W.failNext--; code = 10004; return false; } code = 10009; return true; }
  long magic = 0;
  void SetExpertMagicNumber(ulong m) { magic = m; }
  bool open(int dir, double v, const string &s, double sl, double tp, const string &note) {
    if (!allowed()) return false;
    const Sym &y = W.syms[s];
    double p = dir > 0 ? y.bid + y.spread : y.bid;
    if (note.size() > 31 || v < y.min || (sl > 0 && dir * (p - sl) <= 0) || (tp > 0 && dir * (tp - p) <= 0)) { printf("bad order\n"); abort(); }
    openPos(s, dir, v, sl, tp);
    W.pos.back().magic = W.deals.back().magic = magic;
    W.pos.back().note = note;
    return true;
  }
  bool Buy(double v, const string &s, double, double sl, double tp, const string &n) { return open(1, v, s, sl, tp, n); }
  bool Sell(double v, const string &s, double, double sl, double tp, const string &n) { return open(-1, v, s, sl, tp, n); }
  void SetDeviationInPoints(ulong) {}
  bool SetTypeFillingBySymbol(const string &) { return true; }
  uint ResultRetcode() { return code; }
  string ResultRetcodeDescription() { return code == 10027 ? "auto trading disabled" : "requote"; }
  bool PositionClose(ulong t) { if (!allowed()) return false; Pos *p = find(t); if (!p) { code = 10013; return false; } closePos(t); return true; }
  bool PositionClosePartial(ulong t, double v) {
    if (!allowed()) return false;
    Pos *p = find(t);
    double steps = v / W.syms[p->symbol].step;
    if (!W.hedging || v <= 0 || v >= p->volume || std::fabs(steps - std::round(steps)) > 1e-6) { printf("bad partial close %f\n", v); abort(); }
    closeAt(t, v, exitPrice(*p));
    return true;
  }
  bool PositionModify(ulong t, double sl, double tp) {
    if (!allowed()) return false;
    Pos *p = find(t);
    if (sl > 0 && p->dir * (exitPrice(*p) - sl) <= W.syms[p->symbol].stopsLevel * W.syms[p->symbol].point) { code = 10016; return false; }
    p->sl = sl; p->tp = tp;
    return true;
  }
  bool netting(int dir, double v, const string &s) {
    if (W.hedging) { printf("the guard opened a trade\n"); abort(); }
    if (!allowed()) return false;
    for (auto &p : W.pos) if (p.symbol == s && p.dir == -dir && v < p.volume) { closeAt(p.ticket, v, exitPrice(p)); return true; }
    printf("the guard opened a trade\n"); abort();
  }
  bool Buy(double v, const string &s) { return netting(1, v, s); }
  bool Sell(double v, const string &s) { return netting(-1, v, s); }
  bool OrderDelete(ulong t) { if (!allowed()) return false; for (size_t i = 0; i < W.orders.size(); i++) if (W.orders[i].ticket == t) W.orders.erase(W.orders.begin() + i); return true; }
};

// --- Telegram
inline int WebRequest(const string &, const string &url, const string &, int, const Arr<char> &data, Arr<char> &result, string &) {
  W.urls.push_back(url);
  string body(data.v.begin(), data.v.end()), reply = "{\"ok\":true,\"result\":[]}";
  if (body.empty() || body.back() == 0) { printf("body has a zero\n"); abort(); }
  if (W.httpStatus == 200 && url.find("/sendMessage") != string::npos) W.sent.push_back(body);
  if (W.httpStatus == 200 && url.find("/getUpdates") != string::npos && !W.updates.empty()) { reply = W.updates[0]; W.updates.erase(W.updates.begin()); }
  if (W.httpStatus != 200) reply = "";
  result.v.assign(reply.begin(), reply.end());
  return W.httpStatus;
}
