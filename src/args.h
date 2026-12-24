/* args.h - the command line the unit starts a program with.
 *
 * QtArbiter runs an app's view and its services with "0x<PackageID> 0x<ID of this run> ...". The
 * unit's Qt reads argument 2 when the application object is made and registers the process with
 * QtArbiter under it; without it the unit waits for the app and gives up. Windows CE leaves the
 * program's name out of the command line, so it is put in front here, as Qt's own start-up does. */
#pragma once
#include <ihu/ihu.h>

#define ARGS_MAX 16
typedef struct { int argc; char *argv[ARGS_MAX + 1]; char text[1024]; } prog_args;

static inline void args_get(prog_args *a)
{
  static wchar_t path[260];
  int n = (int)GetModuleFileNameW(0, path, 260), i, o = 0;
  const wchar_t *c = ihu_cmdline;
  a->argc = 0;
  a->argv[a->argc++] = a->text;
  for (i = 0; i < n; i++) a->text[o++] = path[i] < 128 ? (char)path[i] : '?';
  a->text[o++] = 0;
  while (c && *c && a->argc < ARGS_MAX && o < 1000) {
    int quoted = 0;
    while (*c == ' ' || *c == '\t') c++;
    if (!*c) break;
    a->argv[a->argc++] = a->text + o;
    for (; *c && o < 1000 && (quoted || (*c != ' ' && *c != '\t')); c++) {
      if (*c == '"') quoted = !quoted;
      else a->text[o++] = *c < 128 ? (char)*c : '?';
    }
    a->text[o++] = 0;
  }
  for (i = a->argc; i <= ARGS_MAX; i++) a->argv[i] = 0;
}
