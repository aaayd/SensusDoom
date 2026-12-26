#!/usr/bin/env python3
"""Runs build/pkg/Doom.exe, the very file for the unit, in an ARM emulator and plays a little.

  python tests/emulate.py [folder for pictures]      needs: pip install unicorn pillow

On the processor of an IHU 3.0; with CPU=A15 in the environment on that of a 3.2.

Windows CE, Qt, OpenGL ES and the HMI are stand-ins written here, so this shows that the program and the engine in it
work, not that the unit accepts them. Time is made up: Sleep moves the clock."""
import os
import shutil
import struct
import sys
import time
import wave

from PIL import Image
from unicorn import Uc, UcError, UC_ARCH_ARM, UC_HOOK_CODE, UC_MODE_THUMB
from unicorn.arm_const import *

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PKG = os.path.join(HERE, "build", "pkg")
CPU = os.environ.get("CPU", "A9")                        # A9: the processor of an IHU 3.0; A15: of a 3.2
OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "build", "emulate-" + CPU)
UNIT = os.path.join(OUT, "unit")
APP = "\\HDD3\\Qt\\0x000000d0\\app\\"
STUBS, HEAP, HEAP_SIZE, STACKS, BACK = 0x70000000, 0x20000000, 0x04000000, 0x60000000, 0x700FFF00
R = [UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3]

shutil.rmtree(UNIT, ignore_errors=True)
os.makedirs(os.path.join(UNIT, "HDD3", "Qt", "0x000000d0", "data"))
shutil.copytree(PKG, os.path.join(UNIT, "HDD3", "Qt", "0x000000d0", "app"))

uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
uc.ctl_set_cpu_model({"A9": UC_CPU_ARM_CORTEX_A9, "A15": UC_CPU_ARM_CORTEX_A15}[CPU])
uc.reg_write(UC_ARM_REG_C1_C0_2, uc.reg_read(UC_ARM_REG_C1_C0_2) | (0xF << 20))
uc.reg_write(UC_ARM_REG_FPEXC, 0x40000000)
u32 = lambda a: struct.unpack("<I", uc.mem_read(a, 4))[0]
i32 = lambda a: struct.unpack("<i", uc.mem_read(a, 4))[0]
w32 = lambda a, *v: uc.mem_write(a, struct.pack("<%dI" % len(v), *[x & 0xFFFFFFFF for x in v]))


def cstr(a):
    b = b""
    while b"\0" not in b:
        b += bytes(uc.mem_read(a + len(b), 16))
    return b[:b.index(b"\0")].decode("latin-1")


def wstr(a, n=None):
    out = ""
    while n is None or len(out) < n:
        c = struct.unpack("<H", uc.mem_read(a + 2 * len(out), 2))[0]
        if n is None and not c:
            break
        out += chr(c)
    return out


# ---- memory ----
uc.mem_map(HEAP, HEAP_SIZE)
uc.mem_map(STUBS, 0x100000)
uc.mem_map(STACKS, 0x1000000)
heap_at, sizes, spare, heap_top = HEAP, {}, {}, 0


def alloc(n):
    global heap_at
    n = max(8, (n + 7) & ~7)
    if spare.get(n):
        a = spare[n].pop()
        uc.mem_write(a, b"\0" * n)
    else:
        a, heap_at = heap_at, heap_at + n
        assert heap_at < HEAP + HEAP_SIZE, "out of memory"
    sizes[a] = n
    return a


# ---- the program ----
exe = open(os.path.join(PKG, "Doom.exe"), "rb").read()
pe = struct.unpack_from("<I", exe, 0x3C)[0]
opt = pe + 24
entry, base = struct.unpack_from("<I", exe, opt + 16)[0], struct.unpack_from("<I", exe, opt + 28)[0]
size = (struct.unpack_from("<I", exe, opt + 56)[0] + 0xFFF) & ~0xFFF
uc.mem_map(base, size)
for i in range(struct.unpack_from("<H", exe, pe + 6)[0]):
    vs, va, rs, ro = struct.unpack_from("<4I", exe, opt + struct.unpack_from("<H", exe, pe + 20)[0] + 40 * i + 8)
    uc.mem_write(base + va, exe[ro:ro + min(rs, vs)])
names, by_name = [], {}


def stub(name):
    if name not in by_name:
        by_name[name] = STUBS + 4 * len(names)
        uc.mem_write(by_name[name], b"\x70\x47\x00\xbf")      # bx lr
        names.append(name)
    return by_name[name] | 1


o = base + struct.unpack_from("<I", exe, opt + 104)[0]
while u32(o + 12):
    ilt, iat, k = base + (u32(o) or u32(o + 16)), base + u32(o + 16), 0
    while u32(ilt + 4 * k):
        n = cstr(base + u32(ilt + 4 * k) + 2)
        w32(iat + 4 * k, alloc(32) if n.startswith("?staticMetaObject") else stub(n))
        k += 1
    o += 20

# ---- threads: one runs until it sleeps ----
now, events, stop = 1000, [], None
threads, current = [], None


class Thread:
    def __init__(self, fn, arg, name):
        self.name, self.wake, self.top = name, now, STACKS + 0x200000 * (len(threads) + 1) - 64
        for r in R:
            uc.reg_write(r, 0)
        uc.reg_write(R[0], arg)
        uc.reg_write(UC_ARM_REG_SP, self.top)
        uc.reg_write(UC_ARM_REG_LR, BACK | 1)
        uc.reg_write(UC_ARM_REG_PC, fn)
        self.ctx, self.pc = uc.context_save(), fn


def run(t):
    global current, stop
    current, stop = t, None
    uc.context_restore(t.ctx)
    try:
        uc.emu_start(t.pc, BACK)
    except UcError as e:
        print("CRASH in", t.name, e, "pc %x lr %x sp %x" % tuple(uc.reg_read(r) for r in (UC_ARM_REG_PC, UC_ARM_REG_LR, UC_ARM_REG_SP)))
        raise
    if stop is None:
        t.wake = float("inf")                                 # it returned
        return "ended"
    t.pc = uc.reg_read(UC_ARM_REG_LR)
    t.ctx = uc.context_save()
    return stop


def pause(why, until):
    global stop
    stop = why
    current.wake = until
    uc.emu_stop()


def call(fn, *args):
    """calls a function of the program on the GUI thread, which waits in exec()"""
    global stop
    uc.context_restore(gui.ctx)
    for r, v in zip(R, args):
        uc.reg_write(r, v & 0xFFFFFFFF)
    uc.reg_write(UC_ARM_REG_LR, BACK | 1)
    uc.emu_start(fn, BACK)
    return uc.reg_read(R[0])


# ---- the stand-ins ----
files, next_handle = {}, 100
props, links, timers, full_asked, drawn, updates = {}, {}, {}, [], {}, 0
layout = (0, 0, 0, 0, 0, 0, 0)
sound, sound_end = bytearray(), 0
gl_calls, log = {}, []


def real(path):
    return os.path.join(UNIT, *[p for p in path.split("\\") if p])


def arg(i):
    return uc.reg_read(R[i]) if i < 4 else u32(uc.reg_read(UC_ARM_REG_SP) + 4 * (i - 4))


def handle(v):
    global next_handle
    next_handle += 4
    files[next_handle] = v
    return next_handle


def variant(a):
    kind, v = u32(a), u32(a + 4)
    return v - (1 << 32) if kind == 1 and v >> 31 else v if kind == 1 else wstr(u32(v))


def on_call(_uc, at, _size, _):
    global sound_end, updates
    n = names[(at - STUBS) // 4]
    r = 0
    if n == "LocalAlloc": r = alloc(arg(1))
    elif n == "LocalFree":
        spare.setdefault(sizes.pop(arg(0)), []).append(arg(0))
    elif n == "GetTickCount": r = int(now)
    elif n == "Sleep": return pause("sleep", now + max(1, arg(0)))
    elif n == "OutputDebugStringW": log.append((now, wstr(arg(0)).rstrip()))
    elif n == "GetModuleFileNameW":
        t = APP + "Doom.exe"
        uc.mem_write(arg(1), t.encode("utf-16le") + b"\0\0"); r = len(t)
    elif n == "CreateFileW":
        path, w = real(wstr(arg(0))), arg(1) & 0x40000000
        how = arg(4)
        try: r = handle(open(path, ("ab" if how == 4 else "r+b" if how == 3 else "wb") if w else "rb"))
        except OSError: r = 0xFFFFFFFF
    elif n == "ReadFile":
        d = files[arg(0)].read(arg(2)); uc.mem_write(arg(1), d); w32(arg(3), len(d)); r = 1
    elif n == "WriteFile": files[arg(0)].write(bytes(uc.mem_read(arg(1), arg(2)))); w32(arg(3), arg(2)); r = 1
    elif n == "SetFilePointer":
        d = arg(1) - (1 << 32) if arg(1) >> 31 else arg(1)
        files[arg(0)].seek(d, arg(3)); r = files[arg(0)].tell()
    elif n == "GetFileSize": r = os.fstat(files[arg(0)].fileno()).st_size
    elif n == "FlushFileBuffers": files[arg(0)].flush(); r = 1
    elif n == "CloseHandle":
        f = files.pop(arg(0), None); r = 1
        if hasattr(f, "close"): f.close()
    elif n == "DeleteFileW":
        try: os.remove(real(wstr(arg(0)))); r = 1
        except OSError: pass
    elif n == "MoveFileW":
        a, b = real(wstr(arg(0))), real(wstr(arg(1)))
        if os.path.exists(a) and not os.path.exists(b): os.rename(a, b); r = 1
    elif n == "CreateDirectoryW":
        try: os.mkdir(real(wstr(arg(0)))); r = 1
        except OSError: pass
    elif n == "GetFileAttributesW":
        path = real(wstr(arg(0))); r = 0x10 if os.path.isdir(path) else 0x80 if os.path.exists(path) else 0xFFFFFFFF
    elif n == "GetSystemTime": uc.mem_write(arg(0), struct.pack("<8H", 2026, 12, 6, 26, 9, 5, 7, 0))
    elif n == "CreateMutexW": r = handle(None)
    elif n == "WaitForSingleObject": r = 0                 # only for mutexes, which a thread here never has to wait for
    elif n == "ReleaseMutex": r = 1
    elif n == "FindFirstFileW": r = 0xFFFFFFFF
    elif n == "wsprintfW":
        f, k, out = wstr(arg(1)), 2, ""
        parts = f.split("%s"); out = parts[0]
        for p in parts[1:]: out += wstr(arg(k)) + p; k += 1
        uc.mem_write(arg(0), out.encode("utf-16le") + b"\0\0"); r = len(out)
    elif n == "CreateThread":
        events.append((now, "thread", arg(2), arg(3), arg(1))); r = handle(None)
    elif n == "LoadLibraryW": r = handle(wstr(arg(0)))
    elif n == "GetProcAddressW": r = stub(wstr(arg(1)))
    # Qt
    elif n == "?fromWCharArray@QString@@SA?AV1@PBGH@Z":
        t = wstr(arg(1), arg(2)); a = alloc(2 * len(t) + 2); uc.mem_write(a, t.encode("utf-16le") + b"\0\0"); w32(arg(0), a); r = arg(0)
    elif n.startswith("?fromLocalFile"): w32(arg(0), u32(arg(1))); r = arg(0)
    elif n.startswith("?setSource"): props["source"] = wstr(u32(arg(1)))
    elif n == "??0QVariant@@QAA@H@Z": w32(arg(0), 1, arg(1)); r = arg(0)
    elif n == "??0QVariant@@QAA@ABVQString@@@Z": s = alloc(4); w32(s, u32(arg(1))); w32(arg(0), 2, s); r = arg(0)
    elif n.startswith("?setProperty"): props[cstr(arg(1))] = variant(arg(2)); r = 1
    elif n.startswith("?rootObject"): r = 0x7000F000
    elif n.startswith("?connect@"): links[cstr(arg(2))[1:]] = (arg(3), cstr(arg(4))[1:], arg(5)); w32(arg(0), 1); r = arg(0)
    elif n.startswith("?startTimer"): timers[len(timers) + 1] = [arg(1), now + arg(1), arg(0)]; r = len(timers)
    elif n.startswith("?killTimer"): timers[arg(1)][1] = float("inf")
    elif n.startswith("?timerId"): r = u32(arg(0))
    elif n.startswith("?update@"): updates += 1
    elif n.startswith("?exec@"): return pause("exec", float("inf"))
    elif n == "?getWidgetAttribute@QIVIBuiltInSystemUI@@QBA?AUSystemUI_LayoutInfo@@XZ": w32(arg(1), *layout); r = arg(1)
    elif n.startswith("?requestFullScreenView"): full_asked.append(now)
    elif n.startswith("?requestGetStartUp"): w32(arg(1), 0, 0, 0, 0); r = arg(1)
    elif n.startswith("??0"): r = arg(0)
    # OpenGL ES
    elif n.startswith("gl"):
        gl_calls[n] = gl_calls.get(n, 0) + 1
        if n in ("glGetShaderiv", "glGetProgramiv"): w32(arg(2), 1)
        elif n == "glGetIntegerv": w32(arg(1), *((0, 0, 768, 1024) if arg(0) == 0x0BA2 else (4,) if arg(0) == 0x0CF5 else (7,)))
        elif n == "glGetVertexAttribiv": w32(arg(2), 0)
        elif n in ("glCreateShader", "glCreateProgram"): r = 5
        elif n == "glTexSubImage2D": drawn["picture"] = arg(8)
        elif n == "glViewport": drawn["last"] = tuple(arg(i) for i in range(4))
        elif n == "glDrawArrays": drawn["at"] = drawn["last"]
        elif n == "glUniform2fv": drawn["scale"] = struct.unpack("<2f", uc.mem_read(arg(2), 8))
    # sound
    elif n == "waveOutWrite":
        a, length = u32(arg(1)), u32(arg(1) + 4)
        sound.extend(uc.mem_read(a, length))
        sound_end = max(sound_end, now) + length / 4 / 22050 * 1000
        events.append((sound_end, "played", arg(1) + 16))
    elif n in ("waveOutOpen",): w32(arg(0), 77)
    uc.reg_write(R[0], r & 0xFFFFFFFF)


uc.hook_add(UC_HOOK_CODE, on_call, begin=STUBS, end=STUBS + 0xEFFF)


# ---- Qt's side of the signals: the slot is found by name in the program's hand-written meta-object, as Qt does it ----
def slot_id(receiver, name):
    meta = call(u32(u32(receiver)), receiver)
    strings, data = u32(meta + 4), u32(meta + 8)
    text = lambda i: bytes(uc.mem_read(strings + 16 * i + i32(strings + 16 * i + 12), i32(strings + 16 * i + 4))).decode()
    count, at = u32(data + 16), u32(data + 20)
    for i in range(count):
        if text(u32(data + 4 * (at + 5 * i))) + "()" == name:
            return i, u32(meta + 12)
    raise SystemExit("no slot " + name + " among " + str([text(i) for i in range(8)]))


ids = {}


def emit(signal, *values):
    receiver, slot, _how = links[signal]
    if signal not in ids:
        ids[signal] = slot_id(receiver, slot)
    a = SCRATCH
    w32(a, 0, *[a + 64 + 4 * i for i in range(len(values))])
    if values:
        w32(a + 64, *values)
    call(ids[signal][1], receiver, 0, ids[signal][0], a)


def frame():
    emit("afterRendering()")
    emit("frameSwapped()")


def advance(ms):
    """lets the unit run for this long"""
    global now, updates
    end = now + ms
    while now < end:
        for e in sorted(e for e in events if e[0] <= now):
            events.remove(e)
            if e[1] == "thread": threads.append(Thread(e[2], e[3], "thread %d (stack %d)" % (len(threads), e[4])))
            else: w32(e[2], u32(e[2]) | 1)
        for t in list(threads):
            if t.wake <= now:
                run(t)
        for i, t in list(timers.items()):
            if t[1] <= now:
                t[1] = now + t[0]
                w32(SCRATCH + 128, i)
                call(u32(u32(t[2]) + 4 * TIMER_EVENT), t[2], SCRATCH + 128)
        if updates:
            updates = 0
            frame()
        now = min([end] + [t.wake for t in threads if t.wake > now] + [t[1] for t in timers.values() if t[1] > now] + [e[0] for e in events if e[0] > now])


def key(code, ms=120):
    emit("gameKey(int,int)", code, 1)
    advance(ms)
    emit("gameKey(int,int)", code, 0)
    advance(120)


pictures = {}


def shot(name):
    b = bytes(uc.mem_read(drawn["picture"], 320 * 200 * 4))
    im = Image.frombuffer("RGB", (320, 200), b, "raw", "BGRX", 0, 1)
    im.save(os.path.join(OUT, name + ".png"))
    pictures[name] = b
    print("%-12s %3d colours, drawn at %s" % (name, len(im.getcolors(70000)), drawn["at"]))


def place(state):
    global layout
    layout = {2: (0, 0, 0, 0, 0, 0, 2), 3: (8, 320, 748, 576, 8, 499, 3), 4: (10, 56, 748, 856, 10, 56, 4)}[state]
    emit("notifyWillSetWidgetState()")
    emit("notifyDidSetWidgetState()")


UP, DOWN, LEFT, RIGHT, USE, FIRE, MENU, MAP, WEAPON = 0xAD, 0xAF, 0xAC, 0xAE, 0xA2, 0xA3, 27, 9, 0x5D
TIMER_EVENT = 6                                               # its place in QObject's vtable: metaObject, qt_metacast, qt_metacall, destructor, event, eventFilter, this
SCRATCH = alloc(256)
fails = []


def check(what, ok):
    print(("ok    " if ok else "FAIL  ") + what)
    if not ok:
        fails.append(what)


started = time.time()
layout = (8, 320, 748, 576, 8, 499, 3)
cmd = alloc(256)
uc.mem_write(cmd, '0x00000004 0x000000d0 "" "" 0:3:1:0:0x0a:2'.encode("utf-16le") + b"\0\0")
gui = Thread(base + entry, 1, "GUI")
uc.context_restore(gui.ctx)
uc.reg_write(R[2], cmd)
gui.ctx = uc.context_save()
check("start-up reaches the event loop", run(gui) == "exec")
try:
    advance(3000)
    shot("1-tile")
    check("on the home screen the picture is below the banner", drawn["at"] == (props["gameX"], 1024 - props["gameY"] - props["gameHeight"], props["gameWidth"], props["gameHeight"]) and props["gameY"] == 499)
    check("it asks for full screen by itself, once", len(full_asked) == 1)
    emit("fullScreenAsked()")
    check("and again at a tap", len(full_asked) == 2)
    place(4)
    advance(300)
    check("in full screen it is 748 x 561 at the top", drawn["at"] == (10, 1024 - 56 - 561, 748, 561))
    key(FIRE); advance(400); shot("2-menu")
    for _ in range(3): key(FIRE); advance(300)
    advance(2500); shot("3-level")
    emit("gameKey(int,int)", UP, 1); advance(900); emit("gameKey(int,int)", UP, 0); shot("4-walked")
    check("walking changes the view", pictures["4-walked"] != pictures["3-level"])
    before = len(sound)
    emit("gameKey(int,int)", FIRE, 1); advance(250); shot("5-fire"); advance(300); emit("gameKey(int,int)", FIRE, 0); advance(600)
    heard = max(abs(v) for v in struct.unpack("<%dh" % (len(sound[before:]) // 2), sound[before:]))
    check("a shot is heard (peak %d)" % heard, heard > 1000)
    key(MAP); advance(200); shot("6-map"); key(MAP)
    key(MENU); advance(200)
    for _ in range(3): key(DOWN)
    key(FIRE); advance(200); key(FIRE); advance(200); key(FIRE); advance(900); shot("7-saved")
    saves = [os.path.join(r, f) for r, _, fs in os.walk(os.path.join(UNIT, "HDD3")) for f in fs if f.endswith(".dsg")]
    check("a game is saved under the level's name: %s" % [open(s, "rb").read(24).split(b"\0")[0] for s in saves], len(saves) == 1 and open(saves[0], "rb").read(4) == b"E1M1")
    place(3); advance(300); shot("8-a"); advance(1500); shot("8-b")
    check("a game that is played waits on the home screen", pictures["8-a"] == pictures["8-b"])
    check("made small, it stays small", len(full_asked) == 2)
    place(4); emit("gameKey(int,int)", LEFT, 1); advance(700); emit("gameKey(int,int)", LEFT, 0); shot("9-back")
    check("and goes on in full screen", pictures["9-back"] != pictures["8-b"])
    key(MENU); advance(200)                                     # the menu stands where it was left, on "save game"
    for _ in range(2): key(DOWN)
    key(FIRE); advance(300); shot("10-quit"); key(FIRE); advance(2500); shot("11-title")
    check("quit goes to the title", pictures["11-title"] == pictures["1-tile"])
    check("nothing has failed", not props.get("problem"))
    own, shared = (open(os.path.join(UNIT, "HDD3", *p), newline="").read() for p in (("Qt", "0x000000d0", "data", "view.log"), ("homebrew", "logs", "Doom", "view.log")))
    check("the log is in the folder all apps share too", shared.startswith("==== Doom view, 2026-12-26 09:05:07 UTC") and shared.split("\r\n", 1)[1] == own and "Doom" in own)
except (UcError, KeyError) as e:
    fails.append(repr(e))
for t, s in log:
    print("%7d %s" % (t, s))
with wave.open(os.path.join(OUT, "sound.wav"), "wb") as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(22050); w.writeframes(bytes(sound))
print("memory %d kB, %d pictures drawn, %d s of the unit in %.0f s" % ((heap_at - HEAP) // 1024, gl_calls.get("glDrawArrays", 0), now // 1000, time.time() - started))
sys.exit("FAILED: %s" % fails if fails else 0)
