/* plat.c - time, the log, and the end of the game when something is wrong. */
#include <ihu/ihu.h>
#include "plat.h"

volatile int plat_has_failed;
char plat_last_error[256];

unsigned plat_ms(void) { return GetTickCount(); }
void plat_sleep(unsigned ms) { Sleep(ms); }

void plat_log(const char *text)
{
  wchar_t w[256];
  int i = 0;
  for (; text[i] && i < 255; i++) w[i] = (wchar_t)(unsigned char)text[i];
  w[i] = 0;
  ihu_log(L"[game] %s", w);
}

/* The thread stays, asleep: the screen shows the reason (shell.cpp), and the app closes the way every app does. */
void plat_failed(void)
{
  if (!plat_last_error[0]) memcpy(plat_last_error, "Doom has stopped.", 18);
  game_halted = 1;
  plat_has_failed = 1;
  for (;;) Sleep(60000);
}
