/* sound.c - Doom's sound effects, mixed here and played by wave.c. There is no music: that needs a synthesiser. */
#include <string.h>
#include "doomtype.h"
#include "i_sound.h"
#include "m_misc.h"
#include "w_wad.h"
#include "z_zone.h"
#include "plat.h"

int use_libsamplerate;                                 /* settings that i_sound.c expects to exist */
float libsamplerate_scale = 0.65f;

#define CHANNELS 16
static struct {
  const byte *volatile data;                           /* 0: silent. Set last by the game, cleared by the mixer at the end */
  unsigned length, step, left, right;                  /* step: 16.16 samples of the sound for one of the output */
  volatile unsigned serial;                            /* one more for each sound started */
} channel[CHANNELS];

static void mix(short *out, int frames)
{
  static unsigned at[CHANNELS], sub[CHANNELS], seen[CHANNELS];
  for (int i = 0; i < frames; i++) {
    int l = 0, r = 0;
    if (!game_halted) for (int c = 0; c < CHANNELS; c++) {
      const byte *d = channel[c].data;
      if (!d) continue;
      if (seen[c] != channel[c].serial) { seen[c] = channel[c].serial; at[c] = sub[c] = 0; }
      if (at[c] >= channel[c].length) { channel[c].data = 0; continue; }
      int v = (int)d[at[c]] - 128;
      l += v * (int)channel[c].left;
      r += v * (int)channel[c].right;
      sub[c] += channel[c].step;
      at[c] += sub[c] >> 16;
      sub[c] &= 0xFFFF;
    }
    l >>= 1; r >>= 1;                                  /* one sound at full volume is half of the range */
    out[2 * i] = (short)(l > 32767 ? 32767 : l < -32768 ? -32768 : l);
    out[2 * i + 1] = (short)(r > 32767 ? 32767 : r < -32768 ? -32768 : r);
  }
}

static boolean prefix;
static boolean Init(boolean use_sfx_prefix) { prefix = use_sfx_prefix; return wave_start(mix) != 0; }
static void Shutdown(void) {}
static void Update(void) {}

static int GetSfxLumpNum(sfxinfo_t *sfx)
{
  char name[9];
  if (sfx->link) sfx = sfx->link;
  M_snprintf(name, sizeof name, prefix ? "ds%s" : "%s", sfx->name);
  return W_GetNumForName(name);
}

static void UpdateSoundParams(int c, int vol, int sep)
{
  if (c < 0 || c >= CHANNELS) return;
  channel[c].left = (unsigned)((254 - sep) * vol) / 127;
  channel[c].right = (unsigned)(sep * vol) / 127;
}

static int StartSound(sfxinfo_t *sfx, int c, int vol, int sep)
{
  if (c < 0 || c >= CHANNELS) return -1;
  channel[c].data = 0;
  const byte *d = W_CacheLumpNum(sfx->lumpnum, PU_STATIC);   /* stays in memory: all of them are half a megabyte */
  unsigned size = (unsigned)W_LumpLength((unsigned)sfx->lumpnum);
  if (size < 8 || d[0] != 3 || d[1] != 0) return -1;
  unsigned rate = d[2] | (unsigned)d[3] << 8, length = d[4] | (unsigned)d[5] << 8 | (unsigned)d[6] << 16 | (unsigned)d[7] << 24;
  if (length > size - 8 || length <= 48) return -1;
  channel[c].length = length - 32;                     /* 16 bytes of padding at each end, as DMX has it */
  channel[c].step = (rate << 16) / WAVE_RATE;
  UpdateSoundParams(c, vol, sep);
  channel[c].serial++;
  __atomic_thread_fence(__ATOMIC_RELEASE);
  channel[c].data = d + 24;
  return c;
}
static void StopSound(int c) { if (c >= 0 && c < CHANNELS) channel[c].data = 0; }
static boolean SoundIsPlaying(int c) { return c >= 0 && c < CHANNELS && channel[c].data != 0; }

static snddevice_t devices[] = { SNDDEVICE_SB, SNDDEVICE_PAS, SNDDEVICE_GUS, SNDDEVICE_WAVEBLASTER, SNDDEVICE_SOUNDCANVAS, SNDDEVICE_AWE32 };
sound_module_t DG_sound_module = { devices, arrlen(devices), Init, Shutdown, GetSfxLumpNum, Update, UpdateSoundParams, StartSound, StopSound, SoundIsPlaying, 0 };

static boolean MusicInit(void) { return true; }
static void Nothing(void) {}
static void MusicVolume(int v) { (void)v; }
static void *Register(void *data, int len) { (void)data; (void)len; return 0; }
static void UnRegister(void *h) { (void)h; }
static void Play(void *h, boolean looping) { (void)h; (void)looping; }
static boolean Playing(void) { return false; }
music_module_t DG_music_module = { devices, arrlen(devices), MusicInit, Nothing, MusicVolume, Nothing, Nothing, Register, UnRegister, Play, Nothing, Playing, 0 };
