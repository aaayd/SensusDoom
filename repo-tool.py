#!/usr/bin/env python3
# Required Notice: Copyright (c) 2026 aaayd (https://github.com/aaayd)
# PolyForm Noncommercial License 1.0.0: https://polyformproject.org/licenses/noncommercial/1.0.0
"""SPAppstore - make, check and try out an app repository.

A repository is a folder on any HTTPS web host:

    spappstore.json            the index the Store downloads
    packages/<id>-<ver>.zip    one zip per app

  repo-tool.py init   <repo> [--name "My apps"]
  repo-tool.py add    <repo> <app.zip, app.vbf or app folder> [--version 1.2.0] [--summary TEXT] [--author NAME]
                             [--url https://.../app.zip]    the zip is hosted elsewhere (a release page)
                             [--ihu 3.0,3.2]    the IHU versions it is made for; on others it is greyed out
                             [--icon pic.png]   its picture (a PNG), copied to images/; left out, Homebrew looks for
                                                icon.png, tile_icon.png, app_pane.png in the package
                             [--zip]            store the app of a VBF as a zip instead of the VBF itself
                             [--older]          a version from before the one listed, for people to go back to
                             [--forget]         do not keep the version this one replaces
  repo-tool.py remove <repo> <id-or-name> [--version 1.1.0]    the app, or only that older version of it
  repo-tool.py list   <repo>
  repo-tool.py check  <repo>                 the folder: index and every package, as the Store judges them
  repo-tool.py check  <address>              the published repository: user/repo, or a web address
  repo-tool.py test   <repo> [--keep]        install every app with the real Store service, on this PC

A package is the app folder as it sits on the unit: ManifestFile.ini at the top,
next to the view exe, the QML and the icons. The app's ID, name and version
number are read from that manifest. What the manifest has no place for can sit
next to it in a store.json, so that the package says it all itself:

  { "version": "1.0.0", "summary": "What it does", "author": "Me", "ihu": ["3.0"] }

"name" may be given there too; "ihu" left out means every IHU version."""
import argparse
import binascii
import hashlib
import io
import json
import ntpath
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
import zlib

INDEX = "spappstore.json"
STORE_ID = 0x000000C1
# the Store's limits (core/store/store.h); text longer than a limit is cut on the screen
INDEX_MAX = 512 * 1024
PKG_MAX = 400 * 1024 * 1024
IHU_VERSIONS = ("3.0", "3.1", "3.2")
ICON_NAMES = ("icon.png", "tile_icon.png", "app_pane.png")      # where the Store looks for a picture, in this order
ICON_MAX = 1 << 20
VBF_SEARCH = 4 << 20              # the Store reads a VBF up to this size for its picture
MAX_OLD = 12                      # older versions of one app
OLD_KEYS = ("version", "versionCode", "url", "size", "sha256", "ihu")
# what the Store can tell apart, by the display driver in the unit's Windows folder (core/store/ihu_version.c)
UNITS = (("DDI_SGX.dll", ("3.0",)), ("DDI_RGX.dll", ("3.1", "3.2")))
MAX_APPS = 256
ABOUT = "store.json"
TEXT_LIMITS = {"name": 63, "version": 23, "summary": 199, "author": 47}
HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)


class Bad(Exception):
    """something the Store would refuse"""


def parse_u32(v):
    """a number as the Store reads one: an integer, or a string in decimal or 0x hex; 0 if it is neither"""
    if isinstance(v, bool):
        return 0
    if isinstance(v, int):
        return v if 0 < v <= 0xFFFFFFFF else 0
    if isinstance(v, str) and re.fullmatch(r"0[xX][0-9a-fA-F]{1,8}", v):
        return int(v, 16)
    if isinstance(v, str) and re.fullmatch(r"[0-9]{1,10}", v):
        return int(v) if int(v) <= 0xFFFFFFFF else 0
    return 0


# ---- addresses: the same rules as expand_repo / alt_url in core/store/address.c ----------

WORD = r"[A-Za-z0-9._-]+"


def _github(g):
    m = re.fullmatch(r"(%s)/(%s?)(?:\.git)?(?:@(.+)|/(?:tree|blob)/(.+))?" % (WORD, WORD), g, re.I)
    if not m:
        return None
    ref = m.group(3) or m.group(4) or "main"
    if not re.fullmatch(r"%s(/%s)*/?" % (WORD, WORD), ref):
        return None
    ref = ref.rstrip("/")
    return "https://raw.githubusercontent.com/%s/%s/%s%s" % (m.group(1), m.group(2), ref,
                                                             "" if ref.lower().endswith(".json") else "/" + INDEX)


def expand_address(typed):
    """what the Store makes of an address typed on the unit"""
    t = typed.strip().rstrip(" \t/")
    q, scheme = t, False
    if q[:8].lower() == "https://":
        q, scheme = q[8:], True
    elif "://" in q:
        return t
    if q[:15].lower() == "www.github.com/":
        q = q[4:]
    if q[:11].lower() == "github.com/":
        return _github(q[11:]) or t
    if scheme:
        return t
    first = q.split("/", 1)[0]
    if "." in first or ":" in first or first.lower() == "localhost":
        return "https://" + q
    return _github(q) or t


def alt_address(url):
    """where else the Store looks when the address holds no index"""
    if "?" in url or "#" in url:
        return None
    if url.lower().endswith("/main/" + INDEX):
        return url[:-len("/main/" + INDEX)] + "/master/" + INDEX
    if url.lower().endswith(".json"):
        return None
    return url.rstrip("/") + "/" + INDEX


def url_allowed(url):
    u = urllib.parse.urlsplit(url)
    return u.scheme.lower() == "https" and bool(u.hostname)


def fetch(url, limit):
    if not url_allowed(url):
        raise Bad("only https:// addresses are allowed: %s" % url)
    req = urllib.request.Request(url, headers={"User-Agent": "SPAppstore-repo-tool", "Accept-Encoding": "identity"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            data = r.read(limit + 1)
    except urllib.error.HTTPError as e:
        raise Bad("the server answered %d for %s" % (e.code, url))
    except (urllib.error.URLError, OSError) as e:
        raise Bad("cannot reach %s (%s)" % (url, getattr(e, "reason", e)))
    if len(data) > limit:
        raise Bad("%s is larger than the Store accepts" % url)
    return data


def as_index(raw):
    try:
        index = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
    return index if isinstance(index, dict) and "format" in index and "apps" in index else None


def default_branch(url):
    """the default branch of the GitHub repository an index address is in, asked as git asks; None if it cannot be had"""
    m = re.match(r"https://raw\.githubusercontent\.com/([^/]+/[^/]+)/", url)
    if not m:
        return None
    req = urllib.request.Request("https://github.com/%s.git/info/refs?service=git-upload-pack" % m.group(1), headers={"User-Agent": "SPAppstore-repo-tool"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            m = re.search(rb"symref=HEAD:refs/heads/([A-Za-z0-9._/-]+)", r.read(2000))
    except OSError:
        return None
    return m.group(1).decode() if m else None


def find_index(url):
    """(address the index was found at, its bytes), looking where the Store looks"""
    first = None
    for cand in (url, alt_address(url)):
        if not cand:
            continue
        try:
            raw = fetch(cand, INDEX_MAX)
            if as_index(raw) is not None:
                return cand, raw
            raise Bad("%s does not hold a repository index (%s)" % (cand, INDEX))
        except Bad as e:
            first = first or e
    if url.endswith("/main/" + INDEX) and url.count("/") == 6:      # no branch was given: the default one, whatever its name
        branch = default_branch(url)
        if branch and branch not in ("main", "master"):
            cand = url[:-len("main/" + INDEX)] + branch + "/" + INDEX
            raw = fetch(cand, INDEX_MAX)
            if as_index(raw) is not None:
                return cand, raw
    raise first


# ---- packages ----------------------------------------------------------------------------

def manifest_notes(data):
    """where a manifest differs from those of packages known to start on a unit"""
    notes = []
    if data[:2] != b"\xff\xfe":
        notes.append("ManifestFile.ini is not UTF-16 with a byte-order mark, as the unit's own packages are")
    text = data.decode("utf-16", "replace") if data[:2] in (b"\xff\xfe", b"\xfe\xff") else data.decode("utf-8", "replace")
    if "\r\r\n" in text:
        notes.append("ManifestFile.ini has doubled line ends (CR CR LF); packages known to start use plain ones")
    m = re.search(r'^[ \t]*AppStatus[ \t]*=[ \t]*"?([A-Za-z]*)', text, re.M)
    if not m or m.group(1) != "Debug":
        notes.append('[Framework] AppStatus is not "Debug": the packages known to start on a unit all say "Debug"')
    m = re.search(r"^[ \t]*PackageID[ \t]*=[ \t]*(\S+)", text, re.M)
    pid = parse_u32(m.group(1)) if m else 0
    if pid and not 0x50 <= pid <= 0xFF:
        notes.append("PackageID 0x%08X is outside 0x50-0xFF, where every package known to start on a unit has its ID" % pid)
    return notes


def read_manifest(data):
    text = data.decode("utf-16", "replace") if data[:2] in (b"\xff\xfe", b"\xfe\xff") else data.decode("utf-8", "replace")

    def get(key):
        m = re.search(r'^[ \t]*%s[ \t]*=[ \t]*"?([^"\r\n;]*)"?' % key, text, re.M | re.I)
        return m.group(1).strip() if m else ""
    return {k: get(k) for k in ("PackageID", "ApplicationName", "ApplicationVersion", "ViewProcessName",
                                "IconPath", "IconPathOTA")}


SKIP = (".git", ".ds_store", "thumbs.db", "__pycache__")


def zip_folder(folder):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for root, dirs, files in os.walk(folder):
            dirs[:] = sorted(d for d in dirs if d.lower() not in SKIP)
            for f in sorted(files):
                if f.lower() in SKIP:
                    continue
                p = os.path.join(root, f)
                arc = os.path.relpath(p, folder).replace(os.sep, "/")
                info = zipfile.ZipInfo(arc, (2026, 1, 1, 0, 0, 0))      # fixed date: the same folder gives the same zip
                stored = f.lower().endswith((".png", ".jpg", ".zip"))
                with open(p, "rb") as fh:
                    zf.writestr(info, fh.read(), zipfile.ZIP_STORED if stored else zipfile.ZIP_DEFLATED)
    return buf.getvalue()


def lzss(d):
    """the compression of VBF data format 0x10"""
    win, r, out, pos, total = bytearray(1024), 1, bytearray(), 0, len(d) * 8

    def bits(p, n):
        return (int.from_bytes(d[p >> 3:(p >> 3) + 3].ljust(3, b"\0"), "big") >> (24 - (p & 7) - n)) & ((1 << n) - 1)
    while pos + 9 <= total:
        if bits(pos, 1):
            run, pos = [bits(pos + 1, 8)], pos + 9
            out += bytes(run); win[r] = run[0]; r = (r + 1) & 1023
            continue
        i = bits(pos + 1, 10) if pos + 15 <= total else 0
        if not i:
            break
        n, pos = bits(pos + 11, 4) + 2, pos + 15
        for k in range(n):
            c = win[(i + k) & 1023]
            out.append(c); win[r] = c; r = (r + 1) & 1023
    return bytes(out)


def vbf_files(vbf):
    """the app files of a USB-install VBF: {name relative to the app folder: bytes}; every checksum is checked"""
    try:
        depth, end = 0, 0
        for m in re.finditer(rb"[{}]", vbf[vbf.index(b"header"):][:65536]):
            depth += 1 if m.group() == b"{" else -1
            if not depth:
                end = vbf.index(b"header") + m.end()
                break
        head = vbf[:end].decode("latin-1")
        number = lambda key: int(re.search(key + r"\s*=\s*0x([0-9A-Fa-f]+)", head).group(1), 16)
        if zlib.crc32(vbf[end:]) != number("file_checksum"):
            raise Bad("the VBF is damaged: its checksum does not match")
        packed, blocks, o = "data_format_identifier" in head and number("data_format_identifier") == 0x10, [], end
        while o < len(vbf):
            n = struct.unpack_from(">II", vbf, o)[1]
            raw = vbf[o + 8:o + 8 + n]
            raw = lzss(raw) if packed else raw
            if binascii.crc_hqx(raw, 0xFFFF) != struct.unpack_from(">H", vbf, o + 8 + n)[0]:
                raise Bad("the VBF is damaged: a block's checksum does not match")
            blocks.append(raw)
            o += 10 + n
        text = re.search(r"description\s*=\s*\{(.*?)\};", blocks[0].decode("latin-1"), re.S).group(1)
    except (AttributeError, ValueError, IndexError, struct.error):
        raise Bad("this is not a VBF that installs files (firmware and other VBFs cannot be added)")
    out, folder, names = {}, "", []
    for part in "".join(re.findall(r'"([^"\r\n]*)"', text)).split(","):
        key, _, value = part.partition("=")
        if key == "P":
            folder = value
        elif key == "F":
            names.append(ntpath.normpath("\\" + folder + "\\" + value))
    if len(names) != len(blocks) - 1:
        raise Bad("the VBF lists %d files but holds %d" % (len(names), len(blocks) - 1))
    for name, raw in zip(names, blocks[1:]):
        m = re.fullmatch(r"\\HDD3\\Qt\\0x[0-9A-Fa-f]{8}\\app\\(.+)", name, re.I)
        if m:                                              # icons and data that go elsewhere are the Store's own job
            out[m.group(1).replace("\\", "/")] = raw
    if not out:
        raise Bad("the VBF puts nothing into an app folder")
    return out


def zip_files(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name in sorted(files):
            zf.writestr(zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0)), files[name],
                        zipfile.ZIP_STORED if name.lower().endswith((".png", ".jpg", ".zip")) else zipfile.ZIP_DEFLATED)
    return buf.getvalue()


def read_about(data):
    """the package's own store.json, or None; "ihu" comes back as a list, or None for every version"""
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        names = [n for n in zf.namelist() if n.lower() == ABOUT]
        if not names:
            return None
        try:
            about = json.loads(zf.read(names[0]).decode("utf-8-sig"))
        except ValueError as e:
            raise Bad("%s is not valid JSON: %s" % (ABOUT, e))
    if not isinstance(about, dict) or any(not isinstance(about.get(k, ""), str) for k in ("name", "version", "summary", "author")):
        raise Bad('%s must be an object with the texts "name", "version", "summary" and "author"' % ABOUT)
    ihu = about.get("ihu")
    if ihu is not None and (not isinstance(ihu, list) or not ihu or any(v not in IHU_VERSIONS for v in ihu)):
        raise Bad('"ihu" in %s must be a list of %s; leave it out for all' % (ABOUT, ", ".join('"%s"' % v for v in IHU_VERSIONS)))
    return about


def is_vbf(data):
    return data[:4].lower() == b"vbf_"


def is_png(data):
    return data[:4] == b"\x89PNG" and 8 < len(data) <= ICON_MAX


def check_package(data):
    """the checks the Store makes on the unit, so a bad package is caught before it is published"""
    if len(data) > PKG_MAX:
        raise Bad("the package is larger than the Store accepts (%d MB)" % (PKG_MAX >> 20))
    if is_vbf(data):                                       # the Store takes the app out of it too
        data = zip_files(vbf_files(data))
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise Bad("the package is not a zip archive")
    with zf:
        infos = zf.infolist()
        if not infos or len(infos) >= 0xFFFF:
            raise Bad("the package is empty, or has more files than the Store can read")
        for info in infos:
            n = info.filename
            parts = n.rstrip("/").split("/")
            if (n.startswith("/") or re.search(r'[\x00-\x1f\\:*?"<>|]', n) or
                    any(p in ("", ".", "..") or p[-1] in ". " for p in parts)):
                raise Bad("file name not allowed in a package: %r" % n)
            if len(n.encode("utf-8")) > 180:
                raise Bad("file name too long (180 at most): %r" % n)
            if info.flag_bits & 1:
                raise Bad("%s is encrypted; the Store cannot read that" % n)
            if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                raise Bad("%s uses a compression the Store cannot read (use stored or deflate)" % n)
        if sum(i.file_size for i in infos) > PKG_MAX:
            raise Bad("the package unpacks to more than the Store accepts (%d MB)" % (PKG_MAX >> 20))
        lower = {i.filename.lower(): i.filename for i in infos if not i.is_dir()}
        if "manifestfile.ini" not in lower:
            raise Bad("the package has no ManifestFile.ini at its top level (zip the app folder's contents, not the folder)")
        raw_manifest = zf.read(lower["manifestfile.ini"])
        mf = read_manifest(raw_manifest)
        mf["notes"] = manifest_notes(raw_manifest)
        if not parse_u32(mf["PackageID"]):
            raise Bad("the manifest has no usable PackageID")
        if not mf["ViewProcessName"] or mf["ViewProcessName"].lower() not in lower:
            raise Bad("the manifest names %r as its view process, but the package does not contain it" % mf["ViewProcessName"])
        mf["picture"] = next((zf.read(lower[n]) for n in ICON_NAMES if n in lower and is_png(zf.read(lower[n]))), None)
        for key in ("IconPath", "IconPathOTA"):
            if mf[key] and mf[key].lower() not in lower and parse_u32(mf["PackageID"]) != STORE_ID:     # a Store update leaves the unit's icons alone
                raise Bad("the manifest's %s (%s) is not in the package" % (key, mf[key]))
    return mf


def verify_package(data, a):
    """a downloaded or stored package against its index entry; returns notes"""
    if len(data) != a.get("size"):
        raise Bad("is %d bytes, but the index says %s" % (len(data), a.get("size")))
    if hashlib.sha256(data).hexdigest() != str(a.get("sha256", "")).lower():
        raise Bad("does not match the sha256 in the index")
    mf = check_package(data)
    if parse_u32(mf["PackageID"]) != parse_u32(a.get("id")):
        raise Bad("its manifest is for %s, but the index lists it as %s" % (mf["PackageID"], a.get("id")))
    code = parse_u32(mf["ApplicationVersion"])
    notes = list(mf["notes"])
    if code != a.get("versionCode", 0):
        notes.append("the manifest's ApplicationVersion is %d but the index's versionCode is %s" % (code, a.get("versionCode", 0)))
    return notes


# ---- the index ---------------------------------------------------------------------------

def parse_ihu(text):
    """--ihu 3.0,3.2 -> ["3.0", "3.2"]; "all" -> None, which leaves the entry without the field"""
    if text.strip().lower() == "all":
        return None
    got = [v.strip() for v in text.split(",") if v.strip()]
    if not got or any(v not in IHU_VERSIONS for v in got):
        sys.exit("--ihu takes %s, separated by commas, or all" % ", ".join(IHU_VERSIONS))
    return [v for v in IHU_VERSIONS if v in got]


def runs_on(a, unit):
    """does the Store offer this entry on a unit that can be any of these versions"""
    return "ihu" not in a or any(v in a["ihu"] for v in unit)


def index_problems(index, size):
    """what makes the Store refuse the whole index"""
    if not isinstance(index, dict):
        return ["the index is not a JSON object"]
    out = []
    if index.get("format") != 1:
        out.append('"format" must be 1')
    if not isinstance(index.get("apps"), list):
        out.append('"apps" must be a list')
    elif len(index["apps"]) > MAX_APPS:
        out.append("more than %d apps: the Store lists %d in all" % (MAX_APPS, MAX_APPS))
    if size > INDEX_MAX:
        out.append("the index is larger than the Store reads (%d kB)" % (INDEX_MAX >> 10))
    return out


def entry_problems(a, seen):
    """(what makes the Store skip this entry, things worth knowing)"""
    errs, notes = [], []
    if not isinstance(a, dict):
        return ["not a JSON object"], notes
    pid = parse_u32(a.get("id"))
    if not pid:
        errs.append('"id" is not a PackageID (use "0x0000ABCD")')
    elif pid in seen:
        errs.append("the ID 0x%08X is listed twice" % pid)
    seen.add(pid)
    for key in ("name", "url"):
        if not isinstance(a.get(key), str) or not a.get(key):
            errs.append('"%s" is missing' % key)
    url = a.get("url") if isinstance(a.get("url"), str) else ""
    if "://" in url and not url_allowed(url):
        errs.append("the package address must be https://")
    if "://" not in url and (url.startswith("/") or ".." in url.split("/")):
        errs.append('a relative "url" must stay below the index (no leading / and no ..)')
    icon = a.get("icon", "")
    if not isinstance(icon, str) or ("://" in icon and not url_allowed(icon)) or ("://" not in icon and (icon.startswith("/") or ".." in icon.split("/"))):
        errs.append('"icon" must be a PNG below the index, such as images/myapp.png, or an https:// address')
    size = a.get("size")
    if not isinstance(size, int) or isinstance(size, bool) or size <= 0 or size > PKG_MAX:
        errs.append('"size" must be the zip\'s size in bytes (%d MB at most)' % (PKG_MAX >> 20))
    if not re.fullmatch(r"[0-9a-fA-F]{64}", str(a.get("sha256", ""))):
        errs.append('"sha256" must be 64 hex digits')
    if "ihu" in a and (not isinstance(a["ihu"], list) or not a["ihu"] or any(v not in IHU_VERSIONS for v in a["ihu"])):
        errs.append('"ihu" must be a list of %s; leave it out for all' % ", ".join('"%s"' % v for v in IHU_VERSIONS))
    if pid == STORE_ID:
        notes.append("this is the Store itself: only units whose update-repo.txt names this repository are offered it")
    if not parse_u32(a.get("versionCode", 0)):
        notes.append('no "versionCode": units that have the app are never offered an update')
    for key, limit in TEXT_LIMITS.items():
        if isinstance(a.get(key), str) and len(a[key].encode("utf-8")) > limit:
            notes.append('"%s" is longer than %d bytes and is cut on the screen' % (key, limit))
    return errs, notes


def version_problems(a):
    """[(older version, what makes the Store skip it)] for an entry's list of them"""
    if "versions" not in a:
        return []
    if not isinstance(a["versions"], list):
        return [({}, ['"versions" must be a list'])]
    out, seen, top = [], set(), parse_u32(a.get("versionCode", 0)) or 0
    for i, v in enumerate(a["versions"]):
        if not isinstance(v, dict):
            out.append(({}, ["not a JSON object"]))
            continue
        errs, _ = entry_problems(dict(v, id=a.get("id"), name=a.get("name")), set())
        code = parse_u32(v.get("versionCode", 0)) or 0
        if not code or code >= top:
            errs.append('"versionCode" must be a number below that of the app itself (%d)' % top)
        elif code in seen:
            errs.append("the number %d is listed twice" % code)
        if i >= MAX_OLD:
            errs.append("the Store reads %d older versions of an app at most" % MAX_OLD)
        seen.add(code)
        out.append((v, errs))
    return out


def drop_zip(repo, index, url, below="packages"):
    """deletes a package (or picture) of the repository's own that nothing in the index names any more"""
    used = [x.get(k) for a in index["apps"] for x in [a] + list(a.get("versions", [])) for k in ("url", "icon")]
    packages = os.path.abspath(os.path.join(repo, below)) + os.sep
    path = os.path.join(repo, url.replace("/", os.sep))
    if url and "://" not in url and url not in used and os.path.isfile(path) and os.path.abspath(path).startswith(packages):
        os.remove(path)


def load(repo):
    path = os.path.join(repo, INDEX)
    if not os.path.isfile(path):
        sys.exit("%s not found: run `repo-tool.py init %s` first" % (path, repo))
    with open(path, encoding="utf-8") as f:
        index = json.load(f)
    if not isinstance(index, dict) or not isinstance(index.get("apps"), list):
        sys.exit("%s is not a repository index" % path)
    return index


def save(repo, index):
    index["apps"].sort(key=lambda a: str(a.get("name", "")).lower())
    with open(os.path.join(repo, INDEX), "w", encoding="utf-8", newline="\n") as f:
        json.dump(index, f, indent=2, ensure_ascii=False)
        f.write("\n")


def share_hint(repo):
    """the shortest thing users can type for this folder, if it is a checkout of a GitHub repository"""
    def git(*a):
        r = subprocess.run(["git", "-C", repo] + list(a), capture_output=True, text=True)
        return r.stdout.strip() if r.returncode == 0 else ""
    try:
        top, origin, branch = git("rev-parse", "--show-toplevel"), git("remote", "get-url", "origin"), git("rev-parse", "--abbrev-ref", "HEAD")
    except OSError:
        return None
    m = re.search(r"github\.com[:/]([^/]+)/([^/]+?)(?:\.git)?/?$", origin)
    if not top or not m or not branch or branch == "HEAD":
        return None
    name = "%s/%s" % (m.group(1), m.group(2))
    sub = os.path.relpath(os.path.abspath(repo), top).replace(os.sep, "/")
    if sub != ".":
        return "github.com/%s/tree/%s/%s" % (name, branch, sub)
    return name if branch in ("main", "master") else "%s@%s" % (name, branch)


def print_share(repo):
    hint = share_hint(repo)
    if hint:
        print("once pushed, users add it in the Store as:  %s" % hint)
    else:
        print("publish this folder on any https host; users add its address in the Store")


# ---- commands ----------------------------------------------------------------------------

README = """# %(name)s

Apps for SPAppstore, the app installer for the head unit.

## Add this repository

In SPAppstore, open **Repositories**, press **Add repository** and type this
repository's GitHub name, `user/repo`, or the web address of this folder.

## For the maintainer

`repo-tool.py` is in the `tools` folder of SPAppstore; `docs/repositories.md` there explains it.

    python repo-tool.py add    . path/to/app-folder --version 1.0.0 --summary "What it does"
    python repo-tool.py check  .
    python repo-tool.py test   .        # installs every app with the real Store service, on a PC
    python repo-tool.py remove . "App name"

Commit `spappstore.json` and `packages/` and push: the Store reads the published files.
"""


def cmd_init(o):
    os.makedirs(os.path.join(o.repo, "packages"), exist_ok=True)
    if os.path.isfile(os.path.join(o.repo, INDEX)):
        sys.exit("this folder already has an " + INDEX)
    name = o.name or os.path.basename(os.path.abspath(o.repo)) or "Apps"
    index = {"format": 1, "name": name}
    if o.maintainer:
        index["maintainer"] = o.maintainer
    index["apps"] = []
    save(o.repo, index)
    for fname, text in ((".gitattributes", "*.zip binary\n*.vbf binary\n*.png binary\n*.json text eol=lf\n"), (".gitignore", "upload/\n"),
                        ("README.md", README % {"name": name})):
        path = os.path.join(o.repo, fname)
        if not os.path.exists(path):                       # never over an existing file
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
    print("created %s (\"%s\")" % (os.path.join(o.repo, INDEX), name))
    print("next: repo-tool.py add %s <app-folder> --version 1.0.0 --summary \"...\"" % o.repo)


def cmd_add(o):
    index = load(o.repo)
    if os.path.isdir(o.package):
        data = zip_folder(o.package)
    elif os.path.isfile(o.package):
        with open(o.package, "rb") as f:
            data = f.read()
    else:
        sys.exit("%s is not an app folder, a zip or a VBF" % o.package)
    try:
        vbf = is_vbf(data)
        if vbf:
            print("the VBF's app folder: " + ", ".join(sorted(vbf_files(data))))
        if vbf and o.zip:
            files = vbf_files(data)
            if ABOUT not in files:                         # a VBF has no place for this: the zip made from it gets it
                about = {k: getattr(o, k) for k in ("name", "version", "summary", "author") if getattr(o, k)}
                if o.ihu and parse_ihu(o.ihu):
                    about["ihu"] = parse_ihu(o.ihu)
                files[ABOUT] = (json.dumps(about, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
            data, vbf = zip_files(files), False
        mf = check_package(data)
        about = read_about(zip_files(vbf_files(data)) if vbf else data)
        picture = None
        if o.icon:
            with open(o.icon, "rb") as f:
                picture = f.read()
            if not is_png(picture):
                raise Bad("--icon must be a PNG of 1 MB at most")
        elif vbf and len(data) > VBF_SEARCH:               # too large for the Store to look into
            picture = mf["picture"]
    except OSError as e:
        sys.exit(str(e))
    except Bad as e:
        sys.exit(str(e))
    pid = parse_u32(mf["PackageID"])
    if o.url and not url_allowed(o.url):
        sys.exit("--url must be an https:// address")
    code = parse_u32(mf["ApplicationVersion"])
    said = about or {}
    version = o.version or said.get("version") or str(code)
    old = [a for a in index["apps"] if parse_u32(a.get("id")) == pid]
    if o.older and (not old or code >= (parse_u32(old[0].get("versionCode", 0)) or 0)):
        sys.exit("--older: the app has to be listed already, with an ApplicationVersion above this package's %d" % code)
    fname = "0x%08X-%s.%s" % (pid, re.sub(r"[^0-9A-Za-z._-]", "_", version), "vbf" if vbf else "zip")
    packages = os.path.join(o.repo, "packages")
    if o.url:
        os.makedirs(os.path.join(o.repo, "upload"), exist_ok=True)
        stored = os.path.join(o.repo, "upload", fname)
    else:
        os.makedirs(packages, exist_ok=True)
        stored = os.path.join(packages, fname)
    if o.older and (old[0].get("url") == "packages/" + fname):
        sys.exit("--older: the listed version has the same name, %s; give this one another --version" % version)
    with open(stored, "wb") as f:
        f.write(data)
    keep = old[0] if old else {}
    entry = {"id": "0x%08X" % pid, "name": o.name or said.get("name") or mf["ApplicationName"] or keep.get("name") or fname,
             "version": version, "versionCode": code,
             "summary": o.summary if o.summary is not None else said.get("summary", keep.get("summary", "")),
             "author": o.author if o.author is not None else said.get("author", keep.get("author", "")),
             "url": o.url or "packages/" + fname, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    ihu = parse_ihu(o.ihu) if o.ihu is not None else said.get("ihu") if about is not None else keep.get("ihu")
    if ihu is not None:
        entry["ihu"] = [v for v in IHU_VERSIONS if v in ihu]
    if picture and not o.older:
        entry["icon"] = "images/0x%08X.png" % pid
        os.makedirs(os.path.join(o.repo, "images"), exist_ok=True)
        with open(os.path.join(o.repo, entry["icon"]), "wb") as f:
            f.write(picture)
    elif keep.get("icon"):
        entry["icon"] = keep["icon"]
    # the versions people can go back to: the newest first, each number and each package once
    history = list(keep.get("versions", []))
    if o.older:
        history.append({k: entry[k] for k in OLD_KEYS if k in entry})
        entry = {k: v for k, v in keep.items() if k != "versions"}
    elif keep and not o.forget and parse_u32(keep.get("versionCode", 0)):
        history.append({k: keep[k] for k in OLD_KEYS if k in keep})
    top, seen, kept = parse_u32(entry.get("versionCode", 0)) or 0, {entry["url"]}, []
    for v in sorted(reversed(history), key=lambda v: -(parse_u32(v.get("versionCode", 0)) or 0)):
        vcode = parse_u32(v.get("versionCode", 0)) or 0
        if 0 < vcode < top and vcode not in seen and v.get("url") not in seen and len(kept) < MAX_OLD:
            seen |= {vcode, v.get("url")}
            kept.append(v)
    if kept:
        entry["versions"] = kept
    index["apps"] = [a for a in index["apps"] if parse_u32(a.get("id")) != pid] + [entry]
    for a in old:                                          # packages that are not listed any more
        for x in [a] + history:
            drop_zip(o.repo, index, x.get("url", ""))
    save(o.repo, index)
    if o.older:
        print("%s %s can be gone back to (0x%08X, %d kB)" % (entry["name"], version, pid, len(data) // 1024 + 1))
        return
    print("%s %s %s (0x%08X, %d kB)" % ("updated" if old else "added", entry["name"], version, pid, len(data) // 1024 + 1))
    if old and parse_u32(old[0].get("versionCode", 0)) >= code:
        print("note: the manifest's ApplicationVersion (%d) is not higher than the published one (%s): units that "
              "have the app will not be offered this as an update" % (code, old[0].get("versionCode", 0)))
    for note in entry_problems(entry, set())[1] + mf["notes"]:
        print("note: " + note)
    if o.url:
        print("upload %s so that it is served at %s" % (stored, o.url))
        print("(the upload/ folder is only a hand-over: it does not need to be published)")
    else:
        print_share(o.repo)


def cmd_remove(o):
    index = load(o.repo)
    want = parse_u32(o.app)
    hit = [a for a in index["apps"] if (want and parse_u32(a.get("id")) == want) or
           str(a.get("name", "")).lower() == o.app.lower()]
    if len(hit) != 1:
        sys.exit("%s: give the ID or the exact name of one app (see `repo-tool.py list %s`)" %
                 ("no such app" if not hit else "more than one app matches", o.repo))
    a = hit[0]
    if o.version:
        gone = [v for v in a.get("versions", []) if v.get("version") == o.version]
        if not gone:
            sys.exit("%s has no older version %s (see `repo-tool.py list %s`)" % (a.get("name"), o.version, o.repo))
        a["versions"] = [v for v in a["versions"] if v not in gone]
        if not a["versions"]:
            del a["versions"]
    else:
        index["apps"].remove(a)
        gone = [a] + list(a.get("versions", []))
    for v in gone:
        drop_zip(o.repo, index, v.get("url", ""))
        drop_zip(o.repo, index, v.get("icon", ""), "images")
    save(o.repo, index)
    if o.version:
        print("%s %s can no longer be gone back to." % (a.get("name"), o.version))
        return
    print("removed %s %s. Units that have it installed keep it." % (a.get("name"), a.get("version", "")))


def cmd_list(o):
    index = load(o.repo)
    print("%s (%d apps)" % (index.get("name", ""), len(index["apps"])))
    for a in index["apps"]:
        print("  %s  %-28s %-10s %8d bytes  %s" % (a.get("id"), a.get("name"), a.get("version", ""), a.get("size", 0),
                                                   "IHU " + ", ".join(a["ihu"]) if a.get("ihu") else "every IHU"))
        if a.get("versions"):
            print("              older: " + ", ".join(v.get("version", "?") for v in a["versions"]))


def cmd_check(o):
    local = os.path.isdir(o.repo)
    try:
        if local:
            path = os.path.join(o.repo, INDEX)
            if not os.path.isfile(path):
                sys.exit("%s not found" % path)
            with open(path, "rb") as f:
                raw = f.read()
            base = None
        else:
            asked = expand_address(o.repo)
            base, raw = find_index(asked)
            print("index: %s%s" % (base, "" if base == asked else "  (not at %s)" % asked))
    except Bad as e:
        sys.exit("BAD   " + str(e))
    index = as_index(raw)
    fatal = ["this is not a repository index"] if index is None else index_problems(index, len(raw))
    if fatal:
        sys.exit("BAD   " + "; ".join(fatal))
    print("%s (%d apps)" % (index.get("name", ""), len(index["apps"])))
    bad, seen, rows = 0, set(), []
    for a in index["apps"]:
        errs, notes = entry_problems(a, seen)
        rows.append((a, errs, notes, "%s %s" % (a.get("name", "?"), a.get("version", "")) if isinstance(a, dict) else "?"))
        for v, verrs in version_problems(a) if isinstance(a, dict) else []:
            rows.append((dict(v, id=a.get("id"), name=a.get("name")), verrs, [], "%s %s (older)" % (a.get("name", "?"), v.get("version", "?"))))
    for a, errs, notes, label in rows:
        if not errs:
            url = a["url"]
            try:
                if "://" in url:
                    data = None if o.offline else fetch(url, PKG_MAX)
                elif local:
                    path = os.path.join(o.repo, url.replace("/", os.sep))
                    if not os.path.isfile(path):
                        raise Bad("%s is missing" % url)
                    with open(path, "rb") as f:
                        data = f.read()
                else:
                    data = fetch(base[:base.rfind("/") + 1] + url, PKG_MAX)
                if data is None:
                    notes.append("hosted elsewhere, not downloaded (--offline)")
                else:
                    notes += verify_package(data, a)
                if a.get("icon"):                          # without it the app is listed all the same
                    try:
                        if "://" in a["icon"]:
                            pic = None if o.offline else fetch(a["icon"], ICON_MAX)
                        elif local:
                            with open(os.path.join(o.repo, a["icon"].replace("/", os.sep)), "rb") as f:
                                pic = f.read()
                        else:
                            pic = fetch(base[:base.rfind("/") + 1] + a["icon"], ICON_MAX)
                        if pic is not None and not is_png(pic):
                            raise Bad("is not a PNG of 1 MB at most")
                    except (OSError, Bad) as e:
                        notes.append("the picture %s cannot be used: %s" % (a["icon"], e))
            except Bad as e:
                errs.append("package " + str(e))
        only = "  (IHU %s only)" % ", ".join(a["ihu"]) if not errs and "ihu" in a else ""
        print("%s %s%s" % ("BAD  " if errs else "ok   ", label, only))
        for e in errs:
            print("        " + e)
        for n in notes:
            print("        note: " + n)
        bad += bool(errs)
    if bad:
        sys.exit("%d of %d %s would be refused by the Store" % (bad, len(rows), "apps" if len(rows) == len(index["apps"]) else "packages"))
    print("all good" + ("" if local else ": this is what the Store will see"))
    if local:
        print_share(o.repo)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def cmd_test(o):
    """the real Store service installs every app of the folder into a stand-in for the unit's drives"""
    import http.server
    svc = os.path.join(APP, "build", "host", "storesvc.exe")
    if not os.path.isfile(svc):
        sys.exit("this needs the Store service built for the PC: run `python build.py host` in %s" % APP)
    index = load(o.repo)
    work = tempfile.mkdtemp(prefix="spappstore-test-")
    root = os.path.join(work, "unit")
    store_app = os.path.join(root, "HDD3", "Qt", "0x%08X" % STORE_ID, "app")
    os.makedirs(store_app)
    os.makedirs(os.path.join(root, "SD"))
    try:                                                   # roots for packages hosted elsewhere over https
        sys.path.insert(0, APP)
        import build
        shutil.copy(build.cacert(), os.path.join(store_app, "cacert.pem"))
    except (SystemExit, Exception):
        pass

    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass
    web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), lambda *a, **k: Quiet(*a, directory=os.path.abspath(o.repo), **k))
    threading.Thread(target=web.serve_forever, daemon=True).start()
    port = free_port()

    def api(path, post=False):
        req = urllib.request.Request("http://127.0.0.1:%d%s" % (port, path), method="POST" if post else "GET",
                                     data=b"" if post else None)
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read().decode("utf-8"))

    def wait():
        while True:
            s = api("/api/state")
            if not s["job"]["running"]:
                return s
            time.sleep(0.1)

    log = open(os.path.join(work, "service.out"), "wb")
    proc = subprocess.Popen([svc, "--root", root, "--port", str(port), "--allow-http"], stdout=log, stderr=log)
    bad = 0
    try:
        for _ in range(50):
            try:
                api("/api/state")
                break
            except OSError:
                time.sleep(0.1)
        else:
            sys.exit("the Store service did not start (is another storesvc.exe running?)")
        r = api("/api/repo/add?url=" + urllib.parse.quote("http://127.0.0.1:%d/%s" % (web.server_address[1], INDEX)), post=True)
        if not r["ok"]:
            sys.exit("the Store refused the repository: " + r["error"])
        api("/api/refresh", post=True)
        s = wait()
        rep = s["repos"][0]
        if not rep["loaded"]:
            sys.exit("BAD   the Store could not read the index: " + rep["error"])
        print("the Store reads \"%s\": %d of %d apps listed%s" % (rep["name"], rep["apps"], len(index["apps"]),
                                                               ("  (%s)" % rep["error"]) if rep["error"] else ""))
        bad += len(index["apps"]) - rep["apps"]
        listed = {parse_u32(a["id"]): a for a in index["apps"]}
        windows = os.path.join(root, "Windows")
        os.makedirs(windows)
        jobs = []                                          # each app on the first kind of unit it is made for
        for driver, unit in UNITS:
            jobs += [(driver, a) for a in s["apps"] if runs_on(listed[parse_u32(a["id"])], unit) and a["id"] not in [j[1]["id"] for j in jobs]]
        now = None
        for driver, a in jobs:
            if driver != now:                              # the stand-in becomes that kind of unit
                for f in os.listdir(windows):
                    os.remove(os.path.join(windows, f))
                open(os.path.join(windows, driver), "wb").close()
                api("/api/refresh", post=True)
                wait()
                now = driver
            label = "%s %s" % (a["name"], a["version"])
            if a["state"] == "self":
                print("skip  %s: the Store itself; `python tests/selftest.py` tries a Store update" % label)
                continue
            if a["state"] != "available":
                print("BAD   %s: the Store shows it as \"%s\", not installable" % (label, a["state"]))
                bad += 1
                continue
            r = api("/api/install?repo=0&id=" + a["id"], post=True)
            err = wait()["job"]["error"] if r["ok"] else r["error"]
            target = os.path.join(root, "HDD3", "Qt", a["id"], "app")
            if err or not os.path.isfile(os.path.join(target, "ManifestFile.ini")):
                print("BAD   %s: %s" % (label, err or "nothing was installed"))
                bad += 1
                continue
            files = sum(len(f) for _, _, f in os.walk(target))
            icons = [k for k in ("APPICON", "OTAICON") if os.path.isfile(os.path.join(root, "SD", "Qt", k, a["id"] + "001.png"))]
            print("ok    %s: installed, %d files%s" % (label, files, "" if len(icons) == 2 else
                                                         "  (note: %d of 2 icons written)" % len(icons)))
            if not o.keep:
                api("/api/uninstall?id=" + a["id"], post=True)
                err = wait()["job"]["error"]
                if err:
                    print("BAD   %s: could not be removed again: %s" % (label, err))
                    bad += 1
    finally:
        proc.terminate()
        proc.wait()
        log.close()
        web.shutdown()
    if o.keep or bad:
        print("the stand-in unit, with the Store's log in HDD3/Qt/0x%08X/data/store.log: %s" % (STORE_ID, root))
    else:
        shutil.rmtree(work, ignore_errors=True)
    if bad:
        sys.exit("%d problem(s): the Store on a unit would do the same" % bad)
    print("all good: the Store installs every app of this repository")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("init"); p.add_argument("repo"); p.add_argument("--name"); p.add_argument("--maintainer")
    p = sub.add_parser("add"); p.add_argument("repo"); p.add_argument("package"); p.add_argument("--version")
    p.add_argument("--name"); p.add_argument("--summary"); p.add_argument("--author"); p.add_argument("--url")
    p.add_argument("--ihu", metavar="3.0,3.1,3.2", help="the IHU versions the app is made for, or all (the default for a new app)")
    p.add_argument("--icon", metavar="PNG", help="the app's picture"); p.add_argument("--zip", action="store_true", help="store the app of a VBF as a zip")
    p.add_argument("--older", action="store_true", help="a version from before the one listed, for people to go back to")
    p.add_argument("--forget", action="store_true", help="do not keep the version this one replaces")
    p = sub.add_parser("remove"); p.add_argument("repo"); p.add_argument("app"); p.add_argument("--version", help="only this older version of it")
    p = sub.add_parser("list"); p.add_argument("repo")
    p = sub.add_parser("check"); p.add_argument("repo"); p.add_argument("--offline", action="store_true")
    p = sub.add_parser("test"); p.add_argument("repo"); p.add_argument("--keep", action="store_true")
    o = ap.parse_args()
    {"init": cmd_init, "add": cmd_add, "remove": cmd_remove, "list": cmd_list, "check": cmd_check, "test": cmd_test}[o.cmd](o)


if __name__ == "__main__":
    main()
