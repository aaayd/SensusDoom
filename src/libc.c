/* libc.c - the part of the C library that the engine uses, on top of Windows CE. A file name without a leading
 * slash is in the app's data folder, "\HDD3\Qt\0x000000D0\data\"; slashes may be of either kind. */
#include <ihu/ihu.h>
#include "plat.h"

typedef __builtin_va_list va_list;
#define va_start __builtin_va_start
#define va_end __builtin_va_end
#define va_arg __builtin_va_arg
#define va_copy __builtin_va_copy
#define EOF (-1)

extern wchar_t g_base[260];
int errno;

/* ---- characters and strings ---- */
int toupper(int c) { return c >= 'a' && c <= 'z' ? c - 32 : c; }
int tolower(int c) { return c >= 'A' && c <= 'Z' ? c + 32 : c; }
int isspace(int c) { return c == ' ' || (c >= 9 && c <= 13); }
int isprint(int c) { return c >= 32 && c < 127; }
int isdigit(int c) { return c >= '0' && c <= '9'; }
int isalpha(int c) { c = tolower(c); return c >= 'a' && c <= 'z'; }

int strncmp(const char *a, const char *b, size_t n)
{
  for (; n; n--, a++, b++) {
    if (*a != *b) return (unsigned char)*a - (unsigned char)*b;
    if (!*a) break;
  }
  return 0;
}
int strcmp(const char *a, const char *b) { return strncmp(a, b, 0xFFFFFFFFu); }
int strncasecmp(const char *a, const char *b, size_t n)
{
  for (; n; n--, a++, b++) {
    int x = tolower((unsigned char)*a), y = tolower((unsigned char)*b);
    if (x != y) return x - y;
    if (!x) break;
  }
  return 0;
}
int strcasecmp(const char *a, const char *b) { return strncasecmp(a, b, 0xFFFFFFFFu); }
char *strcpy(char *d, const char *s) { char *r = d; while ((*d++ = *s++)) {} return r; }
char *strncpy(char *d, const char *s, size_t n)
{
  size_t i = 0;
  for (; i < n && s[i]; i++) d[i] = s[i];
  for (; i < n; i++) d[i] = 0;
  return d;
}
char *strcat(char *d, const char *s) { strcpy(d + strlen(d), s); return d; }
char *strchr(const char *s, int c)
{
  for (;; s++) {
    if (*s == (char)c) return (char *)s;
    if (!*s) return 0;
  }
}
char *strrchr(const char *s, int c)
{
  const char *r = 0;
  for (;; s++) {
    if (*s == (char)c) r = s;
    if (!*s) return (char *)r;
  }
}
char *strstr(const char *s, const char *what)
{
  size_t n = strlen(what);
  if (!n) return (char *)s;
  for (; *s; s++) if (!strncmp(s, what, n)) return (char *)s;
  return 0;
}

/* ---- memory: each block has its size in front ---- */
void *malloc(size_t n)
{
  unsigned *p = n < 0x7FFFFFF0u ? ihu_alloc(n + 8) : 0;
  if (!p) return 0;
  p[0] = n;
  return p + 2;
}
void free(void *p) { if (p) ihu_free((unsigned *)p - 2); }
void *calloc(size_t n, size_t size) { return size && n > 0x7FFFFFF0u / size ? 0 : malloc(n * size); }   /* ihu_alloc clears */
void *realloc(void *p, size_t n)
{
  void *q = malloc(n);
  if (!q || !p) return q;
  size_t old = ((unsigned *)p)[-2];
  memcpy(q, p, old < n ? old : n);
  free(p);
  return q;
}
char *strdup(const char *s)
{
  size_t n = strlen(s) + 1;
  char *r = malloc(n);
  if (r) memcpy(r, s, n);
  return r;
}

/* ---- numbers ---- */
int abs(int v) { return v < 0 ? -v : v; }
double fabs(double v) { return v < 0 ? -v : v; }
int atoi(const char *s)
{
  unsigned v = 0;
  int neg = 0;
  while (isspace(*s)) s++;
  if (*s == '-' || *s == '+') neg = *s++ == '-';
  while (isdigit(*s)) v = v * 10 + (unsigned)(*s++ - '0');
  return (int)(neg ? 0u - v : v);
}
double atof(const char *s)
{
  double v = 0, part = 1;
  int neg = 0;
  while (isspace(*s)) s++;
  if (*s == '-' || *s == '+') neg = *s++ == '-';
  while (isdigit(*s)) v = v * 10 + (*s++ - '0');
  if (*s == '.') for (s++; isdigit(*s); s++) v += (*s - '0') * (part /= 10);
  return neg ? -v : v;
}

/* 64-bit division, which the compiler calls under this name (divisor first). The quotient only: nothing here
 * takes a 64-bit remainder. The engine divides (a << 16) by 32 bits, which the first branch does in two steps. */
long long __rt_sdiv64(long long by, long long of)
{
  int neg = (by < 0) != (of < 0);
  unsigned long long d = by < 0 ? 0ull - (unsigned long long)by : (unsigned long long)by;
  unsigned long long n = of < 0 ? 0ull - (unsigned long long)of : (unsigned long long)of, q = 0;
  unsigned dl = (unsigned)d, nh = (unsigned)(n >> 32);
  if (!d) return 0;
  if (!(d >> 32) && nh < dl) {                       /* the quotient fits 32 bits: two digits of 16 bits */
    int s = __builtin_clz(dl);
    unsigned v = dl << s, v1 = v >> 16, v0 = v & 0xFFFF;
    unsigned long long u = n << s;
    unsigned uh = (unsigned)(u >> 32), ul = (unsigned)u, u1 = ul >> 16, u0 = ul & 0xFFFF;
    unsigned q1 = uh / v1, r = uh - q1 * v1;
    while (q1 > 0xFFFF || q1 * v0 > ((r << 16) | u1)) { q1--; r += v1; if (r > 0xFFFF) break; }
    unsigned m = (uh << 16) + u1 - q1 * v;
    unsigned q0 = m / v1;
    r = m - q0 * v1;
    while (q0 > 0xFFFF || q0 * v0 > ((r << 16) | u0)) { q0--; r += v1; if (r > 0xFFFF) break; }
    q = ((unsigned long long)q1 << 16) + q0;
  } else {
    unsigned long long r = 0;
    for (int i = 63; i >= 0; i--) {
      r = (r << 1) | ((n >> i) & 1);
      if (r >= d) { r -= d; q |= 1ull << i; }
    }
  }
  return (long long)(neg ? 0ull - q : q);
}

/* ---- printing ---- */
typedef struct { char *at; size_t room; int n; } sink;
static void put(sink *o, char c) { if (o->room > 1) { *o->at++ = c; o->room--; } o->n++; }
static void put_field(sink *o, const char *s, int len, int width, int left, char pad)
{
  if (pad == '0' && len && *s == '-') { put(o, '-'); s++; len--; width--; }
  if (!left) for (int i = len; i < width; i++) put(o, pad);
  for (int i = 0; i < len; i++) put(o, s[i]);
  if (left) for (int i = len; i < width; i++) put(o, ' ');
}
static int digits(char *end, unsigned v, unsigned base, int least, char ten)
{
  int n = 0;
  while (v || n < least) { unsigned d = v % base; *--end = (char)(d < 10 ? '0' + d : ten + d - 10); v /= base; n++; }
  return n;
}
int vsnprintf(char *out, size_t size, const char *f, va_list ap)
{
  sink o = { out, size, 0 };
  for (; *f; f++) {
    char num[48], pad = ' ';
    int left = 0, width = 0, prec = -1, n = 0;
    if (*f != '%') { put(&o, *f); continue; }
    for (f++; *f == '-' || *f == '0' || *f == '+' || *f == ' ' || *f == '#'; f++) { if (*f == '-') left = 1; if (*f == '0') pad = '0'; }
    if (*f == '*') { width = va_arg(ap, int); f++; if (width < 0) { left = 1; width = -width; } }
    else while (isdigit(*f)) width = width * 10 + *f++ - '0';
    if (*f == '.') {
      prec = 0;
      if (*++f == '*') { prec = va_arg(ap, int); f++; }
      else while (isdigit(*f)) prec = prec * 10 + *f++ - '0';
    }
    while (*f == 'l' || *f == 'h' || *f == 'z') f++;   /* int, long and size_t are all 32 bits */
    if (left) pad = ' ';
    switch (*f) {
    case 0: f--; break;
    case 'c': num[0] = (char)va_arg(ap, int); put_field(&o, num, 1, width, left, ' '); break;
    case 's': {
      const char *s = va_arg(ap, const char *);
      if (!s) s = "(null)";
      while ((prec < 0 || n < prec) && s[n]) n++;
      put_field(&o, s, n, width, left, ' ');
      break; }
    case 'd': case 'i': case 'u': case 'x': case 'X': case 'o': case 'p': {
      unsigned v = va_arg(ap, unsigned);
      int neg = (*f == 'd' || *f == 'i') && (int)v < 0;
      int least = prec < 0 ? 1 : prec > 40 ? 40 : prec;
      n = digits(num + 48, neg ? 0u - v : v, *f == 'x' || *f == 'X' || *f == 'p' ? 16 : *f == 'o' ? 8 : 10, least, *f == 'X' ? 'A' : 'a');
      if (neg) num[48 - ++n] = '-';
      put_field(&o, num + 48 - n, n, width, left, prec < 0 ? pad : ' ');
      break; }
    case 'f': case 'g': {                              /* six decimals; enough for the settings file */
      double v = va_arg(ap, double);
      int neg = v < 0;
      if (neg) v = -v;
      v += 0.0000005;
      unsigned whole = v < 4294967295.0 ? (unsigned)v : 0xFFFFFFFFu, part = (unsigned)((v - (double)whole) * 1000000.0);
      n = digits(num + 48, part, 10, 6, 'a');
      num[48 - ++n] = '.';
      n += digits(num + 48 - n, whole, 10, 1, 'a');
      if (neg) num[48 - ++n] = '-';
      put_field(&o, num + 48 - n, n, width, left, pad);
      break; }
    default: put(&o, *f);
    }
  }
  if (size) *o.at = 0;
  return o.n;
}
int snprintf(char *out, size_t n, const char *fmt, ...)
{
  va_list ap;
  va_start(ap, fmt);
  int r = vsnprintf(out, n, fmt, ap);
  va_end(ap);
  return r;
}

/* ---- files ---- */
typedef struct ihu_file {
  HANDLE h;
  int writing, ended, held, at;                        /* the buffer: bytes in it, and how many of them are used */
  DWORD pos;                                           /* where in the file the buffer ends (reading) or starts (writing) */
  char buf[4096];
} FILE;
static FILE out_file, err_file;                        /* these two are the log, line by line */
FILE *const ihu_stdout = &out_file, *const ihu_stderr = &err_file;

static void wide_path(wchar_t *w, const char *path)
{
  int o = 0;
  while (path[0] == '.' && (path[1] == '/' || path[1] == '\\')) path += 2;
  if (*path != '/' && *path != '\\') {
    for (; g_base[o] && o < 200; o++) w[o] = g_base[o];
    for (const char *d = "data\\"; *d; d++) w[o++] = (wchar_t)*d;
  }
  for (; *path && o < 318; path++) w[o++] = *path == '/' ? L'\\' : (wchar_t)(unsigned char)*path;
  while (o > 1 && w[o - 1] == L'\\') o--;
  w[o] = 0;
}
FILE *fopen(const char *path, const char *mode)
{
  wchar_t w[320];
  int writing = mode[0] == 'w';
  wide_path(w, path);
  HANDLE h = CreateFileW(w, writing ? GENERIC_WRITE : GENERIC_READ, FILE_SHARE_READ, 0, writing ? CREATE_ALWAYS : OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, 0);
  if (h == INVALID_HANDLE_VALUE) { errno = 2; return 0; }
  FILE *f = malloc(sizeof *f);
  if (!f) { CloseHandle(h); return 0; }
  f->h = h;
  f->writing = writing;
  return f;
}
int fflush(FILE *f)
{
  DWORD put = 0;
  if (f == &out_file || f == &err_file || !f->writing || !f->held) return 0;
  BOOL ok = WriteFile(f->h, f->buf, (DWORD)f->held, &put, 0) && put == (DWORD)f->held;
  f->pos += (DWORD)f->held;
  f->held = 0;
  return ok ? 0 : EOF;
}
int fclose(FILE *f)
{
  int r = fflush(f);
  if (f->writing) FlushFileBuffers(f->h);
  CloseHandle(f->h);
  free(f);
  return r;
}
size_t fread(void *to, size_t size, size_t n, FILE *f)
{
  size_t want = size * n, got = 0;
  char *d = to;
  while (got < want) {
    DWORD k = 0;
    size_t have = (size_t)(f->held - f->at);
    if (have) {
      if (have > want - got) have = want - got;
      memcpy(d + got, f->buf + f->at, have);
      f->at += (int)have;
      got += have;
      continue;
    }
    if (want - got >= sizeof f->buf) {                 /* large: straight to where it goes */
      if (!ReadFile(f->h, d + got, want - got, &k, 0) || !k) { f->ended = 1; break; }
      got += k;
      f->pos += k;
      continue;
    }
    if (!ReadFile(f->h, f->buf, sizeof f->buf, &k, 0) || !k) { f->ended = 1; break; }
    f->held = (int)k;
    f->at = 0;
    f->pos += k;
  }
  return size ? got / size : 0;
}
static void log_text(FILE *f, const char *s, size_t n)
{
  for (; n; n--, s++) {
    if (*s != '\n' && f->held < 250) { if (*s != '\r') f->buf[f->held++] = *s; if (*s != '\n') continue; }
    f->buf[f->held] = 0;
    if (f->held) {
      if (f == &err_file) strcpy(plat_last_error, f->buf);
      plat_log(f->buf);
    }
    f->held = 0;
    if (*s != '\n') f->buf[f->held++] = *s;
  }
}
size_t fwrite(const void *p, size_t size, size_t n, FILE *f)
{
  const char *s = p;
  size_t left = size * n;
  if (f == &out_file || f == &err_file) { log_text(f, s, left); return n; }
  while (left) {
    size_t k = sizeof f->buf - (size_t)f->held;
    if (k > left) k = left;
    memcpy(f->buf + f->held, s, k);
    f->held += (int)k;
    s += k;
    left -= k;
    if (f->held == (int)sizeof f->buf && fflush(f)) return 0;
  }
  return n;
}
long ftell(FILE *f) { return f->writing ? (long)f->pos + f->held : (long)f->pos - (f->held - f->at); }
int fseek(FILE *f, long at, int whence)
{
  if (f->writing) fflush(f);
  if (whence == 1) at += ftell(f);
  if (whence == 2) at += (long)GetFileSize(f->h, 0);
  if (at < 0) return -1;
  f->ended = 0;
  if (!f->writing && f->held && at <= (long)f->pos && at >= (long)f->pos - f->held) {
    f->at = f->held - (int)((long)f->pos - at);
    return 0;
  }
  f->held = f->at = 0;
  f->pos = (DWORD)at;
  return SetFilePointer(f->h, at, 0, FILE_BEGIN) == 0xFFFFFFFFu ? -1 : 0;
}
int feof(FILE *f) { return f->ended; }
int remove(const char *path) { wchar_t w[320]; wide_path(w, path); return DeleteFileW(w) ? 0 : -1; }
int rename(const char *from, const char *to)
{
  wchar_t a[320], b[320];
  wide_path(a, from);
  wide_path(b, to);
  return MoveFileW(a, b) ? 0 : -1;
}
int mkdir(const char *path, int mode) { wchar_t w[320]; (void)mode; wide_path(w, path); return CreateDirectoryW(w, 0) ? 0 : -1; }

int vfprintf(FILE *f, const char *fmt, va_list ap)
{
  char text[1024];
  int n = vsnprintf(text, sizeof text, fmt, ap);
  fwrite(text, 1, strlen(text), f);
  return n;
}
int fprintf(FILE *f, const char *fmt, ...)
{
  va_list ap;
  va_start(ap, fmt);
  int r = vfprintf(f, fmt, ap);
  va_end(ap);
  return r;
}
int printf(const char *fmt, ...)
{
  va_list ap;
  va_start(ap, fmt);
  int r = vfprintf(&out_file, fmt, ap);
  va_end(ap);
  return r;
}
int putchar(int c) { char x = (char)c; fwrite(&x, 1, 1, &out_file); return c; }
int puts(const char *s) { return printf("%s\n", s); }

/* ---- scanning: %d %i %x %o %s %[...] with a width, which is all the settings file needs ---- */
typedef struct { const char *s; FILE *f; int back; } source;
static int get(source *in)
{
  int c = in->back;
  if (c != -2) { in->back = -2; return c; }
  if (in->s) return *in->s ? (unsigned char)*in->s++ : EOF;
  char x;
  return fread(&x, 1, 1, in->f) ? (unsigned char)x : EOF;
}
static int scan(source *in, const char *f, va_list ap)
{
  int done = 0, c;
  for (; *f; f++) {
    if (isspace(*f)) { while (isspace(c = get(in))) {} in->back = c; continue; }
    if (*f != '%') { if ((c = get(in)) != (unsigned char)*f) { in->back = c; return done ? done : c == EOF ? EOF : 0; } continue; }
    int width = 0, n = 0;
    for (f++; isdigit(*f); f++) width = width * 10 + *f - '0';
    if (!width) width = 0x7FFFFFFF;
    if (*f != '[') { while (isspace(c = get(in))) {} in->back = c; if (c == EOF) return done ? done : EOF; }
    if (*f == 's' || *f == '[') {
      const char *set = 0, *end = 0;
      int inverse = 0;
      if (*f == '[') {
        set = f + 1;
        if (*set == '^') { inverse = 1; set++; }
        end = strchr(set + 1, ']');
        if (!end) return done;
        f = end;
      }
      char *to = va_arg(ap, char *);
      for (; n < width; n++) {
        c = get(in);
        int ok = c != EOF;
        if (ok && set) { int in_set = 0; for (const char *p = set; p < end; p++) in_set |= (unsigned char)*p == c; ok = in_set != inverse; }
        else if (ok) ok = !isspace(c);
        if (!ok) { in->back = c; break; }
        to[n] = (char)c;
      }
      if (!n) return done;
      to[n] = 0;
      done++;
    } else {
      unsigned v = 0, base = *f == 'x' || *f == 'X' ? 16 : *f == 'o' ? 8 : 10;
      int neg = 0;
      c = get(in);
      if (c == '-' || c == '+') { neg = c == '-'; c = get(in); }
      if (*f == 'i' && c == '0') { n = 1; base = 8; c = get(in); if (c == 'x' || c == 'X') { base = 16; c = get(in); } }
      for (;; c = get(in), n++) {
        unsigned d = isdigit(c) ? (unsigned)(c - '0') : isalpha(c) ? (unsigned)(tolower(c) - 'a' + 10) : 99;
        if (d >= base) break;
        v = v * base + d;
      }
      in->back = c;
      if (!n) return done;
      *va_arg(ap, unsigned *) = neg ? 0u - v : v;
      done++;
    }
  }
  return done;
}
int sscanf(const char *s, const char *fmt, ...)
{
  source in = { s, 0, -2 };
  va_list ap;
  va_start(ap, fmt);
  int r = scan(&in, fmt, ap);
  va_end(ap);
  return r;
}
int fscanf(FILE *f, const char *fmt, ...)
{
  source in = { 0, f, -2 };
  va_list ap;
  va_start(ap, fmt);
  int r = scan(&in, fmt, ap);
  va_end(ap);
  if (in.back >= 0 && f->at) f->at--;                  /* the one character read too many is still in the buffer */
  return r;
}

/* ---- the rest ---- */
char *getenv(const char *name) { (void)name; return 0; }
int system(const char *cmd) { (void)cmd; return -1; }
int isatty(int fd) { (void)fd; return 0; }
void exit(int code) { plat_log("the engine called exit"); (void)code; plat_failed(); }
void abort(void) { exit(3); }
