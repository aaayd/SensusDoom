/* main.cpp - Doom for the head unit (Doom.exe), started by QtArbiter when the tile is opened.
 *
 * It registers with the unit under the ID on its command line (args.h), shows qml\main.qml with the unit's own Qt 5.1,
 * answers the HMI (shell.cpp), and runs the game on a thread of its own (game.c). The start-up is Homebrew's
 * (SPAppstore, view/main.cpp), which runs on a car. */
#include "view.h"
#include "args.h"
#include "../ihu/applog.h"

void operator delete(void *) noexcept {}                 /* nothing here is ever freed */
void operator delete(void *, unsigned int) noexcept {}

wchar_t g_base[260];

static QString qs(const wchar_t *s) { return QString::fromWCharArray((const ushort_t *)s, (int)ihu_wcslen(s)); }

static void on_qt_message(QtMsgType type, const QMessageLogContext &, const QString &text)
{
  ihu_log(L"[qt %d] %s", (int)type, (const wchar_t *)text.utf16());
}

/* ---- the game's thread ---- */

/* Windows CE gives a stack its memory page by page, at the first touch of the next one. The compiler does not probe
 * large frames (see ihu/toolchain.py), so the pages are touched here, in order, before the engine needs them. */
static __attribute__((noinline)) void touch_stack(int pages)
{
  volatile char page[4000];
  page[0] = page[3999] = (char)pages;
  if (pages > 1) touch_stack(pages - 1);
  page[1] = page[0];                                     /* not a tail call */
}

static DWORD game_thread(void *)
{
  static char wad[300];
  int n = 0;
  touch_stack(64);
  for (; g_base[n]; n++) wad[n] = g_base[n] == L'\\' ? '/' : (char)g_base[n];
  memcpy(wad + n, "app/" DOOM_WAD, sizeof "app/" DOOM_WAD);
  game_run(wad);
  return 0;
}

/* ---- the log, copied to a USB stick: the unit shows one as the folder \UH<number> ---- */

static void copy_log(const wchar_t *stick)
{
  static BYTE buf[4096];
  wchar_t from[320], to[320];
  DWORD n, put;
  wsprintfW(from, L"%sdata\\view.log", g_base);
  wsprintfW(to, L"\\%s\\Doom-view.log", stick);
  HANDLE a = CreateFileW(from, GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE, 0, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, 0);
  if (a == INVALID_HANDLE_VALUE) return;
  HANDLE b = CreateFileW(to, GENERIC_WRITE, 0, 0, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, 0);
  if (b != INVALID_HANDLE_VALUE) {
    while (ReadFile(a, buf, sizeof buf, &n, 0) && n) WriteFile(b, buf, n, &put, 0);
    FlushFileBuffers(b);
    CloseHandle(b);
  }
  CloseHandle(a);
}

static DWORD log_thread(void *)
{
  for (int i = 0; i < 30; i++) {                         /* every ten seconds for five minutes */
    WIN32_FIND_DATAW fd;
    HANDLE h = FindFirstFileW(L"\\UH*", &fd);
    if (h != INVALID_HANDLE_VALUE) {
      do copy_log(fd.cFileName); while (FindNextFileW(h, &fd));
      FindClose(h);
    }
    Sleep(10000);
  }
  return 0;
}

static void start_thread(DWORD (*fn)(void *), DWORD stack)
{
  DWORD id;
  HANDLE th = CreateThread(0, stack, fn, 0, stack ? 0x10000 /* STACK_SIZE_PARAM_IS_A_RESERVATION */ : 0, &id);
  if (th) CloseHandle(th);
  else ihu_log(L"[view] a thread cannot be started, error %u", GetLastError());
}

extern "C" int ihu_main(void)
{
  static prog_args args;
  wchar_t dir[260], path[320], qdir[300];
  int n = (int)GetModuleFileNameW(0, dir, 260);
  while (n > 0 && dir[n - 1] != L'\\') n--;
  dir[n] = 0;                                              /* "\HDD3\Qt\0x000000D0\app\" */
  int b = n - 1;
  while (b > 0 && dir[b - 1] != L'\\') b--;
  for (int i = 0; i < b; i++) g_base[i] = dir[i];
  wsprintfW(path, L"%sdata", g_base);
  CreateDirectoryW(path, 0);
  wsprintfW(path, L"%sdata\\view.log", g_base);
  DeleteFileW(path);                                       /* one run each: it is on the stick by then */
  ihu_log_to_file(path);
  applog_start(L"\\HDD3", L"Doom", L"view");             /* and to the folder all apps share */
  ihu_log_also = applog_write;
  args_get(&args);
  ihu_log(L"[view] Doom " DOOM_VERSION L" starting in %s with %d arguments: %s", dir, args.argc - 1, ihu_cmdline ? ihu_cmdline : L"(none)");
  start_thread(log_thread, 0);

  wsprintfW(qdir, L"%sqml", dir);
  wsprintfW(path, L"%s\\main.qml", qdir);

  /* Qt objects live for the whole process: allocated generously, never freed */
  qInstallMessageHandler(on_qt_message);
  new (ihu_alloc(1024)) QGuiApplication(args.argc, args.argv, 0x050100);
  QQuickView *view = new (ihu_alloc(1024)) QQuickView(0);
  ihu_log(L"[view] Qt is up");
  view->setResizeMode(QQuickView::SizeRootObjectToView);
  {                                                        /* the whole screen, see-through, as the unit composes apps */
    QSurfaceFormat f = view->window()->requestedFormat();
    f.setSamples(8);
    view->window()->setFormat(f);
    view->window()->resize(768, 1024);
    view->quickWindow()->setColor(QColor(Qt::transparent));
    view->quickWindow()->setClearBeforeRendering(true);
  }

  DoomShell *shell = shell_start(view);
  view->setSource(QUrl::fromLocalFile(qs(path)));
  shell_qml_loaded(shell);
  start_thread(game_thread, 1024 * 1024);
  ihu_log(L"[view] entering the event loop");
  int rc = QGuiApplication::exec();
  ihu_log(L"[view] exit %d", rc);
  return rc;
}
