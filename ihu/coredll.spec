# coredll functions on top of ihu/openihu/spec/coredll.spec. Homebrew uses this one on a car.
@dll COREDLL.dll
BOOL MoveFileW(LPCWSTR from, LPCWSTR to);
void GetSystemTime(void *st);
