//+------------------------------------------------------------------+
//| TelegramBridge.mq5 - carries messages between RiskGuard and your |
//| Telegram bot. Put it on a second chart. It never trades.         |
//| WebRequest blocks the program that calls it, which is why this   |
//| is not part of RiskGuard: a slow network must not delay a close. |
//+------------------------------------------------------------------+
#property copyright "APEX"
#property version   "1.00"
#property description "Telegram messages for RiskGuard. Attach to a second chart."

#include "GuardFiles.mqh"

input string InpBotToken = "";       // Bot token from @BotFather (keep it secret)
input long   InpChatId   = 0;        // Your own chat ID; everyone else is ignored

#define API "https://api.telegram.org/bot"
#define OFFSET_KEY "RG_TG_OFFSET"

ulong g_quietUntil = 0;              // wait after an error
bool  g_guardSilent = false;

string JsonText(const string text)
  {
   string s = text;
   StringReplace(s, "\\", "\\\\");
   StringReplace(s, "\"", "\\\"");
   StringReplace(s, "\r", "");
   StringReplace(s, "\n", "\\n");
   StringReplace(s, "\t", " ");
   return s;
  }

// Returns the HTTP status, or -1.
int Call(const string method, const string body, string &answer)
  {
   char data[], result[];
   string headers = "";
   int size = StringToCharArray(body, data, 0, WHOLE_ARRAY, CP_UTF8) - 1;   // without the final zero
   ArrayResize(data, MathMax(0, size));
   ResetLastError();
   int status = WebRequest("POST", API + InpBotToken + "/" + method, "Content-Type: application/json\r\n",
                           5000, data, result, headers);
   answer = CharArrayToString(result, 0, WHOLE_ARRAY, CP_UTF8);
   if(status == 200)
      return status;
   int wait = 5;
   if(status == -1)
     {
      int error = GetLastError();
      if(error == 4014)
         Print("TelegramBridge: add https://api.telegram.org under Tools > Options > Expert Advisors > Allow WebRequest.");
      else
         Print("TelegramBridge: no connection to Telegram, error ", error);
     }
   else if(status == 401 || status == 404)
     {
      Print("TelegramBridge: Telegram does not accept the bot token.");
      wait = 60;
     }
   else
     {
      Print("TelegramBridge: Telegram answered ", status);
      if(status == 429)
         wait = 30;
     }
   g_quietUntil = GetTickCount64() + (ulong)wait * 1000;
   return status;
  }

int Send(const string text)
  {
   string answer = "";
   return Call("sendMessage", StringFormat("{\"chat_id\":%I64d,\"text\":\"", InpChatId) + JsonText(text) + "\"}", answer);
  }

void SendWaiting()
  {
   for(int i = 0; i < 5; i++)
     {
      string text = "";
      string file = NextMessage(DIR_OUT, text);
      if(file == "")
         return;
      int status = text == "" ? 200 : Send(text);
      // Keep the message until Telegram has it. A message it calls invalid would block the rest.
      if(status != 200 && status != 400)
         return;
      FileDelete(file);
     }
  }

// The number that follows `name`, or -1.
long JsonNumber(const string json, const string name, int from = 0)
  {
   int at = StringFind(json, name, from);
   return at < 0 ? -1 : StringToInteger(StringSubstr(json, at + StringLen(name), 20));
  }

// Only a plain message from the owner's private chat counts. A quote inside a
// message arrives as \" and so can never look like one of these names.
bool FromOwner(const string json)
  {
   int at = StringFind(json, "\"chat\":{\"id\":"), found = 0;
   while(at >= 0)
     {
      if(JsonNumber(json, "\"chat\":{\"id\":", at) != InpChatId)
         return false;
      found++;
      at = StringFind(json, "\"chat\":{\"id\":", at + 1);
     }
   return found == 1 && JsonNumber(json, "\"from\":{\"id\":") == InpChatId
          && StringFind(json, "\"reply_to_message\"") < 0 && StringFind(json, "\"forward_") < 0;
  }

// A command holds only simple characters; anything else returns "".
string CommandIn(const string json)
  {
   int at = StringFind(json, ",\"text\":\"");
   if(at < 0)
      return "";
   at += 9;
   int end = StringFind(json, "\"", at);
   if(end < 0)
      return "";
   string text = StringSubstr(json, at, end - at);
   StringReplace(text, "\\/", "/");
   int n = StringLen(text);
   if(n < 2 || n > 64 || StringGetCharacter(text, 0) != '/')
      return "";
   for(int i = 0; i < n; i++)
     {
      ushort c = StringGetCharacter(text, i);
      bool simple = (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9')
                    || c == ' ' || c == '.' || c == '/' || c == '_' || c == '#' || c == '-';
      if(!simple)
         return "";
     }
   return text;
  }

void Receive()
  {
   string json = "";
   long offset = GlobalVariableCheck(OFFSET_KEY) ? (long)GlobalVariableGet(OFFSET_KEY) : 0;
   if(Call("getUpdates", StringFormat("{\"offset\":%I64d,\"limit\":1,\"timeout\":0,\"allowed_updates\":[\"message\"]}", offset), json) != 200)
      return;
   long update = JsonNumber(json, "\"update_id\":");
   if(update < 0)
      return;
   // Remember it first: a command may be lost by a crash, but never run twice.
   GlobalVariableSet(OFFSET_KEY, (double)(update + 1));
   GlobalVariablesFlush();
   if(!FromOwner(json))
     {
      Print("TelegramBridge: ignored a message that is not a plain message from you.");
      return;
     }
   if((long)TimeGMT() - JsonNumber(json, "\"date\":") > 120)
     {
      Send("Ignored, your message is more than two minutes old. Please send it again.");
      return;
     }
   string command = CommandIn(json);
   if(g_guardSilent)
      Send("RiskGuard is not running, so nobody can answer. The account is NOT protected.");
   else
      PutMessage(DIR_IN, command == "" ? "/help" : command);
  }

void WatchGuard()
  {
   double age = (double)(long)TimeLocal() - (GlobalVariableCheck("RG_HEARTBEAT") ? GlobalVariableGet("RG_HEARTBEAT") : 0.0);
   bool silent = age > 60.0;
   if(silent == g_guardSilent)
      return;
   if(Send(silent ? "PROBLEM. RiskGuard has stopped responding. The account is NOT protected."
           : "RiskGuard is running again.") == 200)
      g_guardSilent = silent;
  }

int OnInit()
  {
   if(InpBotToken == "" || InpChatId <= 0)
     {
      Print("TelegramBridge: fill in the bot token and your own chat ID (a positive number).");
      return INIT_PARAMETERS_INCORRECT;
     }
   FolderCreate("RiskGuard");
   FolderCreate("RiskGuard\\out");
   FolderCreate("RiskGuard\\in");
   return EventSetTimer(2) ? INIT_SUCCEEDED : INIT_FAILED;
  }

void OnDeinit(const int reason)
  {
   EventKillTimer();
  }

void OnTimer()
  {
   if(GetTickCount64() < g_quietUntil || !TerminalInfoInteger(TERMINAL_CONNECTED))
      return;
   WatchGuard();
   SendWaiting();
   if(GetTickCount64() >= g_quietUntil)
      Receive();
  }
