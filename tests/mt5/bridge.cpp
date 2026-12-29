// Plays Telegram traffic against the real TelegramBridge.mq5.
#include "terminal.hpp"
#include "bridge.inc"
#include <functional>
inline long nyOffset(long) { return -4 * 3600; }
static int failures = 0;
#define CHECK(x) do { if (!(x)) { failures++; printf("line %d: %s\n", __LINE__, #x); } } while (0)

static void begin() {
  InpBotToken = "123:SECRET"; InpChatId = 42; W.utc = 1782730800;
  W.gv["RG_HEARTBEAT"] = TimeLocal();
  CHECK(OnInit() == INIT_SUCCEEDED);
}
static void tick(int n = 1) { for (int i = 0; i < n; i++) { W.ms += 2000; W.utc += 2; if (!g_guardSilent) W.gv["RG_HEARTBEAT"] = TimeLocal(); OnTimer(); } }
static string update(const string &text, long chat = 42, long from = 42, long age = 0, const string &extra = "") {
  return StringFormat("{\"ok\":true,\"result\":[{\"update_id\":%d,\"message\":{\"message_id\":5,\"from\":{\"id\":%I64d,\"is_bot\":false,\"first_name\":\"x\"},\"chat\":{\"id\":%I64d,\"type\":\"private\"},\"date\":%I64d,%s\"text\":\"%s\",\"entities\":[{\"offset\":0,\"length\":7,\"type\":\"bot_command\"}]}}]}",
                      900, from, chat, (long)(W.utc - age), extra, text);
}
static string inbox() { for (auto &f : W.files) if (f.first.find("\\in\\") != string::npos) return f.second; return ""; }

static std::map<string, std::function<void()>> S = {
{"messages_are_sent_in_order_and_once", [] {
  begin();
  PutMessage(DIR_OUT, "first \"quoted\"\nline 2 \\"); PutMessage(DIR_OUT, "second");
  tick(3);
  CHECK(W.sent.size() == 2 && W.files.empty());
  CHECK(W.sent[0] == "{\"chat_id\":42,\"text\":\"first \\\"quoted\\\"\\nline 2 \\\\\"}");
  CHECK(W.sent[1] == "{\"chat_id\":42,\"text\":\"second\"}");
}},
{"messages_wait_while_telegram_is_down", [] {
  begin();
  PutMessage(DIR_OUT, "hello");
  W.httpStatus = -1; tick(10);
  CHECK(W.sent.empty() && W.files.size() == 1 && W.urls.size() < 8);
  W.httpStatus = 200; tick(4);
  CHECK(W.sent.size() == 1);
  for (auto &s : W.printed) CHECK(s.find("SECRET") == string::npos);
}},
{"your_command_reaches_the_guard", [] {
  begin(); W.updates.push_back(update("\\/closeall yes")); tick();
  CHECK(inbox() == "/closeall yes");
  CHECK(W.gv["RG_TG_OFFSET"] == 901);
}},
{"strangers_are_ignored", [] {
  begin();
  W.updates.push_back(update("/closeall yes", 43, 43));
  W.updates.push_back(update("/closeall yes", 42, 43));
  W.updates.push_back(update("/closeall yes", -42, 42));
  W.updates.push_back(update("/closeall yes", 421, 421));
  W.updates.push_back(update("x \\\"chat\\\":{\\\"id\\\":42} \\\"from\\\":{\\\"id\\\":42}", 43, 43));
  tick(6);
  CHECK(inbox() == "" && W.sent.empty());
}},
{"forwarded_messages_and_replies_are_ignored", [] {
  begin();
  W.updates.push_back(update("/closeall yes", 42, 42, 0, "\"forward_origin\":{\"type\":\"user\"},"));
  W.updates.push_back(update("/closeall yes", 42, 42, 0, "\"reply_to_message\":{\"chat\":{\"id\":42},\"text\":\"/pause\"},"));
  tick(3);
  CHECK(inbox() == "");
}},
{"old_messages_are_refused", [] {
  begin(); W.updates.push_back(update("/closeall yes", 42, 42, 500)); tick();
  CHECK(inbox() == "" && W.sent.size() == 1);
}},
{"strange_text_only_gets_help", [] {
  begin(); W.updates.push_back(update("/size ..\\\\..\\\\x")); tick();
  CHECK(inbox() == "/help");
}},
{"silent_guard_is_reported_once", [] {
  begin(); tick(2);
  W.gv["RG_HEARTBEAT"] = TimeLocal() - 100; W.ms += 2000; OnTimer();
  CHECK(W.sent.size() == 1 && W.sent[0].find("NOT protected") != string::npos);
  tick(5); CHECK(W.sent.size() == 1);
  W.updates.push_back(update("/status")); tick();
  CHECK(W.sent.size() == 2 && inbox() == "");
  W.gv["RG_HEARTBEAT"] = TimeLocal(); tick();
  CHECK(W.sent.size() == 3 && W.sent[2].find("running again") != string::npos);
}},
{"needs_token_and_private_chat", [] { CHECK(OnInit() == INIT_PARAMETERS_INCORRECT); InpBotToken = "x"; InpChatId = -100; CHECK(OnInit() == INIT_PARAMETERS_INCORRECT); }},
};
int main(int argc, char **argv) {
  if (argc < 2) { for (auto &s : S) printf("%s\n", s.first.c_str()); return 0; }
  S.at(argv[1])();
  return failures > 0;
}
