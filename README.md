# Doom for Sensus

Doom (the shareware episode) as an app for Volvo Sensus head units: Windows CE 7, ARM, Qt 5.1. The engine is
[doomgeneric](https://github.com/ozkl/doomgeneric).

> [!CAUTION]
> **Only play while parked.** Unofficial software can damage the head unit; you use this at your own risk.

**State:** works on a car with IHU 3.2; other versions have not been tried.

## Install

**With [Homebrew](https://github.com/aaayd/SPAppstore):** **Doom** is in its app list, from [SPAppstore-Repo](https://github.com/aaayd/SPAppstore-Repo).

**With a USB stick:** `python build.py car <XX>` writes `build/car/Doom_v0.1.1.vbf`. Put it alone in the root of a FAT32 stick, and
go on as with [Homebrew's VBF](https://github.com/aaayd/SPAppstore/blob/main/docs/car-install.md). It uses the same part number as
Homebrew's VBF, so `<XX>` must be higher than the letters of either one you installed last, and the next one of either must be higher again.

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

## When it does not work

With a USB stick plugged in, the app copies its log to it as `Doom-view.log`, every ten seconds for the first five minutes. What to look for:

| Line | |
|---|---|
| `[screen] first picture drawn ... OpenGL error 0` | the picture works |
| `[screen] no gl...`, `a shader does not compile` | it does not, and why |
| `[sound] waveOutOpen: 0` | the unit accepted the sound output; another number is its error |
| `[view] so far N pictures by the game, M drawn, T ms` | twice, 30 seconds apart, gives the speed: Doom makes 35 a second |

## Build

Python 3.9 or later and `pip install ziglang`.

```sh
python build.py repo        # packages/ and spappstore.json, for Homebrew
python build.py car <XX>    # the VBF for a USB stick
```

For an update raise `Version` and `VersionName` in `app.conf`. `--wad DOOM.WAD` builds with your own WAD; do not publish that.

## Tests

```sh
pip install unicorn pillow PySide6_Essentials
python build.py package
python tests/emulate.py     # the real Doom.exe on an emulated ARM processor: title, new game, shoot, save, quit
python tests/controls.py    # the touch controls, with several fingers
```

Windows CE, Qt, OpenGL and the HMI are stand-ins in the first one.

## Inside

`engine/` is doomgeneric, unmodified. `src/`: `main.cpp` start-up, `shell.cpp` the unit's HMI, `game.c` the game's thread and keys, `screen.c`
the picture (an OpenGL texture drawn in Qt's `afterRendering`), `sound.c` and `wave.c` sound, `libc.c` the C library. `qml/` the controls,
`ihu/` compiler set-up.

## Licence

GPL 2.0, except for the shareware WAD and a few other parts: see [THIRD-PARTY.md](THIRD-PARTY.md). Not affiliated with id Software or Volvo.
