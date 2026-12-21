# Third-party notices

## ScummVM

This repository vendors the full ScummVM source from
[scummvm/scummvm](https://github.com/scummvm/scummvm), tag `v2026.4.0`,
commit `7d2709da5136866589f7602f5f5a7b17de03420e`. The corresponding pristine
upstream tree is `15648d3f185ec67c551fde20ad4223ab47bd2bd7`; the source is
under `third_party/scummvm/`.

ScummVM is distributed under GPLv3-or-later, with bundled components and files
that may carry their own terms. Preserve and consult ScummVM's upstream
`COPYING`, `COPYRIGHT`, `AUTHORS`, `LICENSES/`, and per-file notices; this
notice does not replace or relicense them. See the [downstream modifications
record](docs/scummvm-downstream.md) for this project's dated changes.

The firmware data image includes ScummVM's `kyra.dat` engine data only. It
does not include game files. Before distributing firmware binaries, provide
access to the exact corresponding source and build/install scripts and review
the applicable GPLv3 source and Installation Information requirements. This
is a technical checklist, not a legal determination.

## Browser installer

The browser installer bundles Espressif esptool-js and esp-flasher-stub (Apache-2.0), @noble/hashes (MIT) for the flash transfer checksum, pako (MIT and zlib) for compression and ZIP checks, atob-lite (MIT), and @wasm-os/mklfs (MIT) with littlefs (BSD-3-Clause). See [web/notices.txt](web/notices.txt) and the generated `licenses.txt` for credits and license texts. The npm lock pins the exact browser dependencies. The firmware package also includes `GPL.txt`, `firmware-notices.txt` with ESP-IDF and component terms, and `install.txt`. Its source link identifies the matching project revision, not the tip of a moving branch.

The installer uses the Latin regular webfonts Jacquard 24 and Jersey 25 by The Soft Type Project Authors, distributed under the [SIL Open Font License 1.1](web/fonts-OFL.txt). Both the static site and the downloadable installer include the copyright notices and license in `licenses.txt`.
