/* applog.h - the log folder that all apps share, so that any app can read the logs of any other:
 *
 *     \HDD3\homebrew\logs\<App>\<program>.log       this run, for example Weather\view.log and Weather\service.log
 *     \HDD3\homebrew\logs\<App>\<program>.1.log     the run before, and so on to .9
 *
 * This file is the same in every app and needs nothing of any app, Homebrew included: copy it, do not change it.
 *
 * An app that reads: list the folders, and *.log in each. Open them with FILE_SHARE_READ | FILE_SHARE_WRITE, and not for long.
 * The names move on at each start, so know a run by its first line ("==== ..."), of which a file can have several.
 * An app that writes: nothing private (position, VIN, network names). Any app can read this.
 *
 * Include it in exactly one source file of a program (it holds the open file), after the Win32 declarations. Then
 *     applog_start(L"\\HDD3", L"Weather", L"view");     once, at the start
 *     applog_write(line, length);                       for each line, with its line end
 * It comes on top of the app's own log in data\. If anything here fails, the app goes on without it. */
#pragma once

#define APPLOG_OLD 9                                   /* runs kept besides this one */
#define APPLOG_MOST (512u * 1024u)                     /* bytes; a longer run goes on in a new file */

static struct { HANDLE file, lock; DWORD size; wchar_t stem[300]; } applog;     /* stem: the path without ".log" */

/* out = a + b, where out may be a; 0 if it does not fit */
static int applog_join(wchar_t *out, const wchar_t *a, const wchar_t *b)
{
  int n = 0, fits;
  while (*a && n < 319) out[n++] = *a++;
  fits = !*a;                                          /* before b goes there, if out is a */
  while (*b && n < 319) out[n++] = *b++;
  out[n] = 0;
  return fits && !*b;
}

/* the path of the run that is `old` runs back; 0 is this one */
static void applog_path(wchar_t *out, int old)
{
  wchar_t end[8] = L".0.log";
  end[1] = (wchar_t)(L'0' + old);
  applog_join(out, applog.stem, old ? end : L".log");
}

/* Moves each run one back and opens a new file. A file that another program holds open cannot be moved: if that one only
 * reads, this run is added to the end of it; if it writes, it is this same program running already, and there is no log. */
static void applog_open(void)
{
  static wchar_t from[320], to[320];
  HANDLE h;
  applog.file = 0;
  applog_path(to, 0);
  h = CreateFileW(to, GENERIC_WRITE, 0, 0, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, 0);
  if (h != INVALID_HANDLE_VALUE) {                     /* there is one, and nobody has it open */
    int i;
    CloseHandle(h);
    applog_path(to, APPLOG_OLD);
    DeleteFileW(to);
    for (i = APPLOG_OLD - 1; i >= 0; i--) {
      applog_path(from, i);
      applog_path(to, i + 1);
      MoveFileW(from, to);                             /* fails for those that do not exist yet */
    }
  }
  applog_path(to, 0);
  h = CreateFileW(to, GENERIC_WRITE, FILE_SHARE_READ, 0, OPEN_ALWAYS, FILE_ATTRIBUTE_NORMAL, 0);
  if (h == INVALID_HANDLE_VALUE) return;
  applog.size = GetFileSize(h, 0);
  SetFilePointer(h, 0, 0, FILE_END);
  applog.file = h;
}

static void applog_write(const char *line, unsigned n)
{
  DWORD put = 0;
  if (!applog.lock) return;
  WaitForSingleObject(applog.lock, 0xFFFFFFFFu);
  if (applog.file && applog.size > APPLOG_MOST) { CloseHandle(applog.file); applog_open(); applog.size = 0; }   /* 0: also when it could not be moved, or each line would try again */
  if (applog.file) {
    WriteFile(applog.file, line, n, &put, 0);
    FlushFileBuffers(applog.file);                     /* the unit may lose power at any time */
    applog.size += put;
  }
  ReleaseMutex(applog.lock);
}

static int applog_number(char *to, unsigned v, int digits)
{
  char t[12];
  int n = 0, i;
  do { t[n++] = (char)('0' + v % 10u); v /= 10u; } while (v || n < digits);
  for (i = 0; i < n; i++) to[i] = t[n - 1 - i];
  return n;
}

/* The first line of a run: "==== Weather view, 2026-12-26 09:05:07 UTC by the unit's clock, 71 s after the unit started" */
static void applog_first_line(const wchar_t *app, const wchar_t *program)
{
  static const char SEP[] = "-- :: ";
  WORD t[8] = { 0 };                                   /* SYSTEMTIME: year, month, day of the week, day, hour, minute, second */
  static const int AT[6] = { 0, 1, 3, 4, 5, 6 };
  const char *s;
  char l[220];
  int n = 0, i;
  GetSystemTime((void *)t);
  for (s = "==== "; *s; ) l[n++] = *s++;
  for (i = 0; app[i] && i < 40; i++) l[n++] = app[i] < 128 ? (char)app[i] : '?';
  l[n++] = ' ';
  for (i = 0; program[i] && i < 40; i++) l[n++] = program[i] < 128 ? (char)program[i] : '?';
  l[n++] = ','; l[n++] = ' ';
  for (i = 0; i < 6; i++) {
    n += applog_number(l + n, t[AT[i]], i ? 2 : 4);
    l[n++] = SEP[i];                                   /* 2026-12-26 09:05:07 and a blank */
  }
  for (s = "UTC by the unit's clock, "; *s; ) l[n++] = *s++;
  n += applog_number(l + n, GetTickCount() / 1000u, 1);
  for (s = " s after the unit started\r\n"; *s; ) l[n++] = *s++;
  applog_write(l, (unsigned)n);
}

/* drive: L"\\HDD3"; in a test on a PC the folder that stands in for it. It is never made: on the unit a missing one means
 * that the drive is not there. app and program: letters and digits, the same in every version. */
static void applog_start(const wchar_t *drive, const wchar_t *app, const wchar_t *program)
{
  static const wchar_t *const PARTS[] = { L"\\homebrew", L"\\logs", L"\\" };
  static wchar_t a[320], b[320];
  int i;
  if (applog.lock || GetFileAttributesW(drive) == 0xFFFFFFFFu) return;
  if (!applog_join(a, drive, L"")) return;
  for (i = 0; i < 3; i++) {
    if (!applog_join(b, a, PARTS[i])) return;
    if (i == 2 && !applog_join(b, b, app)) return;
    CreateDirectoryW(b, 0);                            /* fails if it is there already */
    applog_join(a, b, L"");
  }
  if (!applog_join(b, a, L"\\") || !applog_join(a, b, program)) return;
  for (i = 0; a[i]; i++) if (i >= 290) return;
  applog_join(applog.stem, a, L"");
  applog_open();
  if (!applog.file) return;
  applog.lock = CreateMutexW(0, 0, 0);
  applog_first_line(app, program);
}
