/* wave.c - sound output through waveOut. Its functions are looked up while running and everything happens on a thread
 * of its own: if this unit has no waveOut, or it blocks, the game goes on without sound. */
#include <ihu/ihu.h>
#include "plat.h"

typedef struct { WORD tag, channels; DWORD rate, bytes_per_second; WORD block, bits, extra; } wave_format;
typedef struct wave_header { char *data; DWORD length, recorded, user, flags, loops; struct wave_header *next; DWORD reserved; } wave_header;
#define DONE 1

#define FRAMES 512
#define BUFFERS 4                                      /* 93 ms in all */
static short samples[BUFFERS][FRAMES * 2];
static wave_header header[BUFFERS];
static void (*mixer)(short *, int);

static DWORD play(void *unused)
{
  (void)unused;
  HANDLE dll = LoadLibraryW(L"coredll.dll"), out = 0;
  int (*open)(HANDLE *, UINT, const wave_format *, DWORD, DWORD, DWORD) = dll ? GetProcAddressW(dll, L"waveOutOpen") : 0;
  int (*prepare)(HANDLE, wave_header *, UINT) = dll ? GetProcAddressW(dll, L"waveOutPrepareHeader") : 0;
  int (*write)(HANDLE, wave_header *, UINT) = dll ? GetProcAddressW(dll, L"waveOutWrite") : 0;
  if (!open || !prepare || !write) { ihu_log(L"[sound] no waveOut on this unit"); return 0; }
  wave_format f = { 1, 2, WAVE_RATE, WAVE_RATE * 4, 4, 16, 0 };
  int e = open(&out, 0xFFFFFFFFu, &f, 0, 0, 0);
  ihu_log(L"[sound] waveOutOpen: %d", e);
  if (e) return 0;
  for (int i = 0; i < BUFFERS; i++) {
    header[i].data = (char *)samples[i];
    header[i].length = sizeof samples[i];
    if ((e = prepare(out, &header[i], sizeof header[i]))) { ihu_log(L"[sound] waveOutPrepareHeader: %d", e); return 0; }
    header[i].flags |= DONE;
  }
  for (int i = 0; ; i = (i + 1) % BUFFERS) {
    while (!(*(volatile DWORD *)&header[i].flags & DONE)) Sleep(5);
    mixer(samples[i], FRAMES);
    header[i].flags &= ~(DWORD)DONE;
    if ((e = write(out, &header[i], sizeof header[i]))) { ihu_log(L"[sound] waveOutWrite: %d, no more sound", e); return 0; }
  }
}

int wave_start(void (*mix)(short *, int))
{
  DWORD id;
  mixer = mix;
  HANDLE th = CreateThread(0, 0, play, 0, 0, &id);
  if (th) CloseHandle(th);
  return th != 0;
}
