//+------------------------------------------------------------------+
//| AgentTools.mqh - messages and symbol search, used by both agents |
//+------------------------------------------------------------------+
#ifndef AGENT_TOOLS
#define AGENT_TOOLS

string g_speaker = "AGENT";
string g_noteKey[];
ulong  g_noteAt[];

string Money(double x)
  {
   return x < 0.0 ? StringFormat("-$%.2f", -x) : StringFormat("$%.2f", x);
  }

void Notify(const string key, const string text, int quietSeconds)
  {
   ulong now = GetTickCount64();
   int n = ArraySize(g_noteKey), at = -1;
   for(int i = 0; i < n; i++)
      if(g_noteKey[i] == key)
         at = i;
   if(at >= 0 && now - g_noteAt[at] < (ulong)quietSeconds * 1000)
      return;
   if(at < 0)
     {
      ArrayResize(g_noteKey, n + 1);
      ArrayResize(g_noteAt, n + 1);
      at = n;
      g_noteKey[at] = key;
     }
   g_noteAt[at] = now;
   Print(g_speaker, ": ", text);
   PutMessage(DIR_OUT, g_speaker + ". " + text);
  }

string FindSymbol(const string wanted)
  {
   string w = wanted;
   StringTrimLeft(w);
   StringTrimRight(w);
   StringToUpper(w);
   if(w == "")
      return "";
   for(int i = 0; i < SymbolsTotal(false); i++)
     {
      string name = SymbolName(i, false), upper = name;
      StringToUpper(upper);
      if(StringFind(upper, w) == 0 && SymbolSelect(name, true))
         return name;
     }
   return "";
  }
#endif
