#!/usr/bin/env python3
"""Build Doom for Sensus.

  python build.py package    build/pkg: the app folder as it sits on the unit
  python build.py repo       the same, then packages/ and spappstore.json: what Homebrew installs from
  python build.py car <XX>   the same as package, then build/car: a VBF for a USB stick. XX = version letters,
                             higher than those of any VBF installed this way before, Homebrew's included

  --wad <file>               another WAD in place of wad/doom1.wad (not for publishing: only the shareware one may be passed on)

Needs Python 3.9 or later and `pip install ziglang`."""
import glob
import os
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "ihu"))
import manifest  # noqa: E402
import toolchain  # noqa: E402

SDK, OUT, SRC = (os.path.join(HERE, *p) for p in (("ihu", "openihu"), ("build",), ("src",)))
CONF = manifest.read_conf(os.path.join(HERE, "app.conf"))
SUMMARY = "Need we say more"


def compile_all(jobs):
    """[(command, source, object)]: all of them, several at a time, if older than any source"""
    newest = max(os.path.getmtime(f) for d in ("src", "ihu", "engine") for f in glob.glob(os.path.join(HERE, d, "**", "*.*"), recursive=True)
                 if f.endswith((".h", ".py", ".spec", ".imports")))
    newest = max(newest, os.path.getmtime(os.path.join(HERE, "app.conf")), os.path.getmtime(__file__))
    todo = [j for j in jobs if not os.path.isfile(j[2]) or os.path.getmtime(j[2]) < max(newest, os.path.getmtime(j[1]))]
    print("compiling %d of %d files" % (len(todo), len(jobs)))

    def one(j):
        r = subprocess.run(j[0] + ["-c", "-o", j[2], j[1]], capture_output=True, text=True)
        return r.returncode, os.path.basename(j[1]) + "\n" + r.stderr.strip() if r.stderr.strip() else ""
    with ThreadPoolExecutor(min(8, os.cpu_count() or 4)) as pool:
        results = list(pool.map(one, todo))
    for code, text in results:
        if text:
            print(text)
    if any(code for code, _ in results):
        sys.exit("FAILED")


def program(wad_name):
    out = os.path.join(OUT, "ihu")
    os.makedirs(os.path.join(out, "engine"), exist_ok=True)
    tc = toolchain.Ihu(SDK, out)
    tc.imports("coredll", [os.path.join(SDK, "spec", "coredll.spec"), os.path.join(HERE, "ihu", "coredll.spec")])
    tc.cxx_imports("qt", os.path.join(SRC, "qt.imports"))
    tc.cflags.append("-ffile-prefix-map=%s=." % HERE)      # no path of this PC in the program
    libc = ["-I", os.path.join(HERE, "ihu", "libc")]
    # the engine is compiled as for a small Unix: that is the path through it with the fewest assumptions
    engine = (tc.cflags + libc + ["-I", os.path.join(HERE, "engine"), "-I", SRC, "-U_WIN32", "-U_MSC_VER", "-D__GNUC__=4", "-fsigned-char", "-fwrapv",
              "-fno-strict-aliasing", "-DFEATURE_SOUND", "-DDOOMGENERIC_RESX=320", "-DDOOMGENERIC_RESY=200"])
    jobs = []
    for f in sorted(glob.glob(os.path.join(HERE, "engine", "*.c"))):
        extra = ["-DI_Quit=game_quit"] if os.path.basename(f) == "m_menu.c" else []
        jobs.append((tc.cc + engine + ["-w"] + extra, f, os.path.join(out, "engine", os.path.basename(f)[:-2] + ".o")))
    for f in ("game.c", "sound.c"):
        jobs.append((tc.cc + engine + ["-Wall"], os.path.join(SRC, f), os.path.join(out, f[:-2] + ".o")))
    for f in ("libc.c", "plat.c", "wave.c", "screen.c"):
        jobs.append((tc.cc + tc.cflags + ["-Wall"], os.path.join(SRC, f), os.path.join(out, f[:-2] + ".o")))
    names = ['-DDOOM_VERSION=L"%s"' % CONF["VersionName"], '-DDOOM_WAD="%s"' % wad_name]
    for f in ("main.cpp", "shell.cpp"):
        jobs.append((tc.cxx + tc.cflags + tc.cxxflags + names + ["-Wall"], os.path.join(SRC, f), os.path.join(out, f[:-4] + ".o")))
    compile_all(jobs)
    return tc.link(CONF["ViewProcess"], [j[2] for j in jobs], ["coredll", "qt"])


def package(wad):
    name = os.path.basename(wad).lower()                # the engine tells the game from the file's name
    exe = program(name)
    pkg = os.path.join(OUT, "pkg")
    shutil.rmtree(pkg, ignore_errors=True)
    shutil.copytree(os.path.join(HERE, "qml"), os.path.join(pkg, "qml"))
    for f in glob.glob(os.path.join(HERE, "assets", "*.png")) + [exe, os.path.join(HERE, "LICENSE"), os.path.join(HERE, "THIRD-PARTY.md")]:
        shutil.copy(f, pkg)
    shutil.copy(wad, os.path.join(pkg, name))
    manifest.write_manifest(CONF, os.path.join(pkg, "ManifestFile.ini"))
    print("package folder %s (%d kB)" % (pkg, sum(os.path.getsize(os.path.join(r, f)) for r, _, fs in os.walk(pkg) for f in fs) // 1024))
    return pkg


def repo(wad):
    pkg, tool = package(wad), [sys.executable, os.path.join(HERE, "repo-tool.py")]
    if not os.path.isfile(os.path.join(HERE, "spappstore.json")):
        subprocess.check_call(tool + ["init", HERE, "--name", "Doom for Sensus"])
    subprocess.check_call(tool + ["add", HERE, pkg, "--version", CONF["VersionName"], "--summary", SUMMARY, "--author", "id Software / doomgeneric", "--ihu", "3.0,3.2"])
    subprocess.check_call(tool + ["check", HERE])


def car(wad, letters):
    pkg, out = package(wad), os.path.join(OUT, "car")
    lzss = os.path.join(OUT, "lzss.exe" if os.name == "nt" else "lzss")
    subprocess.check_call(toolchain.zig("cc") + ["-O2", "-w", "-o", lzss, os.path.join(HERE, "tools", "lzss.c")])
    shutil.rmtree(out, ignore_errors=True)
    subprocess.check_call([sys.executable, os.path.join(HERE, "tools", "deploy-vbf.py"), "pack", pkg, out, "--lzss", lzss,
                           "--sw-version", letters, "--app-version", CONF["VersionName"]])


if __name__ == "__main__":
    a, wad_file = sys.argv[1:], os.path.join(HERE, "wad", "doom1.wad")
    if "--wad" in a and a.index("--wad") + 1 < len(a):
        i = a.index("--wad")
        wad_file = os.path.abspath(a[i + 1])
        del a[i:i + 2]
    if a == ["package"]: package(wad_file)
    elif a == ["repo"]: repo(wad_file)
    elif len(a) == 2 and a[0] == "car": car(wad_file, a[1])
    else: sys.exit(__doc__)
