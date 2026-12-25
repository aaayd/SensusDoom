# Doom for Sensus

Doom (the shareware episode) as an app for Volvo Sensus head units: Windows CE 7, ARM, Qt 5.1. The engine is
[doomgeneric](https://github.com/ozkl/doomgeneric).

> [!CAUTION]
> **Only play while parked.** Unofficial software can damage the head unit; you use this at your own risk.

**For IHU 3.0 and 3.2.** It works on a car with 3.2. On a 3.0 nobody has tried it: from 0.1.2 on it is built for that processor too, and
runs on an emulated one. On a 3.0 do not use anything older. Whether it runs on a 3.1 is not known.

## Install

**Already have [Homebrew](https://github.com/aaayd/SPAppstore)?** Install **Doom** from its app list. You do not need a USB stick.

Otherwise, you need a USB stick formatted as **FAT32**.

1. Download the `.vbf` file from the [latest release](../../releases/latest).
2. Copy it to the **root** of the USB stick, not into a folder. Remove any other `.vbf` files from the stick.
3. Plug the stick into the car.
4. The car offers a **Gracenote** update. That is this app: install it.
5. When it has finished installing, leave the USB stick in, lock the car and leave it for **4-5 minutes**.
6. Unlock the car and turn it back on. Check that **Doom** is among your apps.
7. Once you see it there, you can take out the USB stick.

If the car says *"a newer version is installed"*, [build it yourself](#build) with higher letters.

## Play

It goes to full screen by itself a second after it opens. Made small, it stays small and the game waits; tap it to go on.

| | in the game | in a menu |
|---|---|---|
| stick | walk and turn | up and down, sliders |
| FIRE, or the picture | shoot | choose, yes |
| USE | doors, switches | back, no |
| < STEP, STEP > | step sideways | |
| RUN | stays on until tapped again | |
| WEAPON, MAP, MENU | next weapon, map, menu | |

A saved game gets the name of its level. "Quit" goes to the title. There are sound effects but no music.

## Build

Python 3.9 or later and `pip install ziglang`.

```sh
python build.py repo        # packages/ and spappstore.json, for Homebrew
python build.py car <XX>    # the VBF for a USB stick
```

Replace `<XX>` with two capital letters. They must be higher than any you have installed before, or the car refuses the file. Homebrew's
VBF counts too: both use the same part number. The released file has `CD`. The finished VBF is in `build/car/`.

For an update raise `Version` and `VersionName` in `app.conf`. `--wad DOOM.WAD` builds with your own WAD; do not publish that.

## Tests

```sh
pip install unicorn pillow PySide6_Essentials
python build.py package
python tests/emulate.py     # the real Doom.exe on an emulated ARM processor, that of a 3.0 (CPU=A15: a 3.2): title, new game, shoot, save, quit
python tests/controls.py    # the touch controls, with several fingers
```

Windows CE, Qt, OpenGL and the HMI are stand-ins in the first one.

## Licence

GPL 2.0, except for the shareware WAD and a few other parts: see [THIRD-PARTY.md](THIRD-PARTY.md). Not affiliated with id Software or Volvo.
