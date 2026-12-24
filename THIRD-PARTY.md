# Whose work this is

| Part | By | Licence |
|---|---|---|
| `engine/` | id Software; Chocolate Doom (Simon Howard and others); [doomgeneric](https://github.com/ozkl/doomgeneric) (ozkl), commit `e257a09`. Unmodified files. | GPL 2.0, see `LICENSE` |
| `wad/doom1.wad` | id Software: the shareware release of Doom 1.9, unmodified | Doom's shareware licence: free to pass on, not to be sold or changed. Not covered by the GPL. |
| `assets/` | the Doom logo, taken from `wad/doom1.wad` by `tools/make-icons.py` | id Software's, as the WAD; a trademark of its owner |
| `ihu/openihu/` | [OpenIHU](https://github.com/x119/OpenIHU) (X119) | MIT, see `ihu/openihu/LICENSE` |
| start-up, HMI and toolchain code in `src/` and `ihu/`, `tools/deploy-vbf.py` | [Homebrew / SPAppstore](https://github.com/aaayd/SPAppstore); the HMI sequence follows sls13n's [sensus-sdk](https://github.com/sls13n/sensus-sdk) | GPL 2.0, see below |
| `repo-tool.py` | SPAppstore | PolyForm Noncommercial 1.0.0 |

`Doom.exe` contains GPL code, so its source is offered under the GPL 2.0: https://github.com/aaayd/SensusDoom

The files taken from [SPAppstore](https://github.com/aaayd/SPAppstore) are under the PolyForm Noncommercial License there. Their author,
aaayd, allows the copies in `src/`, `ihu/`, `qml/`, `tools/` and `build.py` here to be used under the GPL 2.0 as well. SPAppstore itself keeps
its licence, and so does `repo-tool.py`, a separate program that is not part of the app.
