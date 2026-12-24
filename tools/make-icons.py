#!/usr/bin/env python3
"""Makes the app's icons (needs Pillow) -> assets/*.png: the Doom logo, taken out of the shareware WAD (its menu picture,
M_DOOM), on a dark tile. The tile leaves room around it: the unit scales the whole canvas, as its own packages expect."""
import os
import struct
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
wad = open(os.path.join(HERE, "wad", "doom1.wad"), "rb").read()
count, table = struct.unpack_from("<II", wad, 4)
lumps = {}
for i in range(count):
    at, size, name = struct.unpack_from("<II8s", wad, table + 16 * i)
    lumps.setdefault(name.rstrip(b"\0").decode("latin-1"), wad[at:at + size])


def picture(name):
    """a picture of the WAD: columns of runs of pixels, each a number in the palette"""
    d, pal = lumps[name], lumps["PLAYPAL"]
    w, h = struct.unpack_from("<HH", d)
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    for x in range(w):
        o = struct.unpack_from("<I", d, 8 + 4 * x)[0]
        while d[o] != 255:
            for k in range(d[o + 1]):
                c = 3 * d[o + 3 + k]
                im.putpixel((x, d[o] + k), tuple(pal[c:c + 3]) + (255,))
            o += d[o + 1] + 4
    return im


logo = picture("M_DOOM")
logo = logo.crop(logo.getbbox())
print("logo", logo.size)
W = 1024
big = Image.new("RGBA", (W, W), (0, 0, 0, 0))
ImageDraw.Draw(big).rounded_rectangle([112, 112, 912, 912], 120, fill="#120c0a", outline="#7a2414", width=14)
wide = 700                                            # pixels of the game are 1.2 times as high as wide
tall = round(logo.height * 1.2 * wide / logo.width)
logo = logo.resize((logo.width * 8, logo.height * 8), Image.NEAREST).resize((wide, tall), Image.LANCZOS)
big.alpha_composite(logo, ((W - wide) // 2, (W - tall) // 2))
for name, size in (("app_pane", 84), ("icon", 84), ("mini", 80), ("tile_icon", 176)):
    big.resize((size, size), Image.LANCZOS).save(os.path.join(HERE, "assets", name + ".png"))
