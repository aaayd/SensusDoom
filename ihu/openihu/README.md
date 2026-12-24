# openihu/

Third-party files SPAppstore builds with, copied unmodified from the OpenIHU SDK
v0.1 (commit 86e343f), MIT licence (see `LICENSE` in this folder):

* `crt/`: process entry point and a few helpers for Windows CE 7 programs built without a C library
* `include/ihu/`: hand-written Windows CE declarations
* `spec/coredll.spec`: the coredll functions that are imported
* `tools/ihu-cefix.py`: post-link fix-ups the unit's loader needs
* `tools/ihu-manifest.py`: writes `ManifestFile.ini` from `app.conf`

SPAppstore is a separate project. These files are used under their licence;
that is the whole relationship.
