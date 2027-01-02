//+------------------------------------------------------------------+
//| GuardFiles.mqh - messages between RiskGuard and TelegramBridge.  |
//| One small file per message in MQL5\Files\RiskGuard\out and \in.  |
//+------------------------------------------------------------------+
#ifndef GUARD_FILES
#define GUARD_FILES

#define DIR_OUT "RiskGuard\\out\\"
#define DIR_IN  "RiskGuard\\in\\"

int    g_fileCounter = 0;
string g_fileTag = "";          // keeps the files of two programs apart

bool PutMessage(const string dir, const string text)
  {
   string name;
   do
     {
      g_fileCounter++;
      name = dir + StringFormat("%I64d_%05d", (long)TimeLocal(), g_fileCounter) + g_fileTag;
     }
   while(FileIsExist(name + ".txt"));
   int h = FileOpen(name + ".tmp", FILE_WRITE | FILE_TXT | FILE_ANSI, '\t', CP_UTF8);
   if(h == INVALID_HANDLE)
     {
      Print("RiskGuard: cannot write a message file, error ", GetLastError());
      return false;
     }
   FileWriteString(h, text);
   FileClose(h);
   // The rename makes the message appear complete or not at all.
   return FileMove(name + ".tmp", 0, name + ".txt", FILE_REWRITE);
  }

// Oldest message in the directory, or "" when there is none.
string NextMessage(const string dir, string &text)
  {
   string name = "", oldest = "";
   long f = FileFindFirst(dir + "*.txt", name);
   if(f == INVALID_HANDLE)
      return "";
   do
     {
      if(oldest == "" || StringCompare(name, oldest) < 0)
         oldest = name;
     }
   while(FileFindNext(f, name));
   FileFindClose(f);
   if(oldest == "")
      return "";
   int h = FileOpen(dir + oldest, FILE_READ | FILE_TXT | FILE_ANSI, '\t', CP_UTF8);
   if(h == INVALID_HANDLE)
      return "";
   text = "";
   while(!FileIsEnding(h))
     {
      if(text != "")
         text += "\n";
      text += FileReadString(h);
     }
   FileClose(h);
   return dir + oldest;
  }
#endif
