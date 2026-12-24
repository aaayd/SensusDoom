/* game.c - Doom itself (engine/, doomgeneric) on a thread of its own: pictures out, keys in.
 *
 * The engine draws 35 pictures a second into a buffer. Three buffers change hands without a lock: one the engine
 * writes, one the screen shows, and the latest finished one, whose number is in "ready". */
#include <string.h>
#include <stdlib.h>
#include "doomgeneric.h"
#include "doomkeys.h"
#include "doomstat.h"
#include "d_main.h"
#include "m_config.h"
#include "m_controls.h"
#include "plat.h"

#define FRESH 4u
static unsigned pictures[3][GAME_W * GAME_H];
static unsigned ready = 1, writing = 0, showing = 2;
volatile unsigned game_pictures;
volatile int game_halted;

static volatile int place = GAME_HIDDEN;
static unsigned lost;                                  /* time spent halted, which the game must not notice */

extern int messageToPrint, saveStringEnter;            /* m_menu.c */

void DG_Init(void) {}
void DG_SetWindowTitle(const char *title) { plat_log(title); }
void DG_SleepMs(uint32_t ms) { plat_sleep(ms); }
uint32_t DG_GetTicksMs(void) { return plat_ms() - lost + 1; }   /* 0 has a meaning in i_timer.c */

void DG_DrawFrame(void)
{
  memcpy(pictures[writing], DG_ScreenBuffer, sizeof pictures[0]);
  writing = __atomic_exchange_n(&ready, writing | FRESH, __ATOMIC_ACQ_REL) & 3;
  game_pictures++;
}

const unsigned *game_picture(int *fresh)
{
  *fresh = (__atomic_load_n(&ready, __ATOMIC_ACQUIRE) & FRESH) != 0;
  if (*fresh) showing = __atomic_exchange_n(&ready, showing, __ATOMIC_ACQ_REL) & 3;
  return game_pictures ? pictures[showing] : 0;
}

/* ---- keys: written by the GUI thread, read by the game's ---- */
#define KEYS 64u
static volatile unsigned short keys[KEYS];
static volatile unsigned key_in, key_out;

void game_key(int key, int down)
{
  unsigned at = key_in;
  if (at - key_out >= KEYS) return;
  keys[at % KEYS] = (unsigned short)((key & 0xFF) | (down ? 0x100 : 0));
  __atomic_store_n(&key_in, at + 1, __ATOMIC_RELEASE);
}

/* The few buttons on the screen mean what is wanted at that moment. In a menu FIRE chooses and USE goes back; to a
 * question they answer yes and no; and for a saved game, which needs a name, FIRE types the name of the level. */
static unsigned char typed[16];
static unsigned typed_n, typed_at, fire_as = KEY_FIRE, use_as = KEY_USE;

static void type_name(void)
{
  unsigned n = 0;
  if (gamemode == commercial) {
    typed[n++] = 'm'; typed[n++] = 'a'; typed[n++] = 'p'; typed[n++] = ' ';
    if (gamemap > 9) typed[n++] = (unsigned char)('0' + gamemap / 10);
  } else {
    typed[n++] = 'e'; typed[n++] = (unsigned char)('0' + gameepisode); typed[n++] = 'm';
  }
  typed[n++] = (unsigned char)('0' + gamemap % 10);
  typed[n++] = KEY_ENTER;
  typed_n = n;
  typed_at = 0;
}

int DG_GetKey(int *pressed, unsigned char *key)
{
  if (typed_at < typed_n) { *pressed = 1; *key = typed[typed_at++]; return 1; }
  if (key_out == __atomic_load_n(&key_in, __ATOMIC_ACQUIRE)) return 0;
  unsigned k = keys[key_out % KEYS];
  __atomic_store_n(&key_out, key_out + 1, __ATOMIC_RELEASE);
  *pressed = (k & 0x100) != 0;
  *key = (unsigned char)k;
  if (*key == KEY_FIRE) {
    if (*pressed && saveStringEnter) { type_name(); *key = typed[typed_at++]; return 1; }
    if (*pressed) fire_as = messageToPrint ? 'y' : menuactive ? KEY_ENTER : KEY_FIRE;
    *key = (unsigned char)fire_as;
  } else if (*key == KEY_USE) {
    if (*pressed) use_as = messageToPrint ? 'n' : saveStringEnter ? KEY_ESCAPE : menuactive ? KEY_BACKSPACE : KEY_USE;
    *key = (unsigned char)use_as;
  }
  return 1;
}

/* m_menu.c calls this in place of I_Quit (build.py): a tile app is closed by the unit, so "quit" goes to the title */
void game_quit(void)
{
  M_SaveDefaults();
  D_StartTitle();
}

/* ---- running it ---- */
void game_place(int p) { place = p; }

/* in the small place on the home screen the demos go on, but a game that is being played waits */
static int halted(void) { return place == GAME_HIDDEN || (place == GAME_TILE && usergame && !demoplayback); }

void game_run(const char *wad)
{
  static char *argv[] = { "doom", "-iwad", 0, "-mb", "8", 0 };
  argv[2] = (char *)wad;
  doomgeneric_Create(5, argv);
  key_prevweapon = '[';                                /* after the settings file, which knows neither */
  key_nextweapon = ']';
  plat_log("the game is up");
  for (;;) {
    if (halted()) {
      unsigned since = plat_ms();
      M_SaveDefaults();
      game_halted = 1;
      while (halted()) plat_sleep(50);
      lost += plat_ms() - since;
      game_halted = 0;
    }
    doomgeneric_Tick();
  }
}
