# Third-party notices

ESP of the Beholder includes the third-party software listed below. Each
component remains under its own license.

## ScummVM

The full ScummVM source is included under `third_party/scummvm/`. It comes from
[scummvm/scummvm](https://github.com/scummvm/scummvm), tag `v2026.4.0`, commit
`7d2709da5136866589f7602f5f5a7b17de03420e`. ScummVM is licensed under the GNU
General Public License, version 3 or later. Some bundled files carry their
own terms. ScummVM's [`COPYING`](third_party/scummvm/COPYING),
[`COPYRIGHT`](third_party/scummvm/COPYRIGHT),
[`AUTHORS`](third_party/scummvm/AUTHORS),
[`LICENSES/`](third_party/scummvm/LICENSES) and per-file notices list its
authors and licenses. Changes made by this project are listed in the
[downstream modifications record](docs/scummvm-downstream.md).

The firmware includes ScummVM's `kyra.dat` engine data file. It does not
include any game files.

## Firmware

The firmware is built with Espressif's
[ESP-IDF](https://github.com/espressif/esp-idf) (Apache-2.0) and these
ESP Component Registry components:

| Component | License |
|---|---|
| espressif/cmake_utilities | Apache-2.0 |
| espressif/esp_codec_dev | Apache-2.0 |
| espressif/i2c_bus | Apache-2.0 |
| espressif/libpng (libpng) | PNG Reference Library License version 2 |
| espressif/zlib (zlib) | zlib |
| georgik/ogg (libogg) | BSD-3-Clause |
| joltwallet/littlefs | MIT |
| littlefs, included in joltwallet/littlefs | BSD-3-Clause |
| waveshare/esp_lcd_hx8394 | MIT |

The firmware download includes the full license texts in
`firmware-notices.txt` and the GPL in `GPL.txt`.

## Browser installer

The browser installer includes:

| Component | License |
|---|---|
| Espressif esptool-js and esp-flasher-stub | Apache-2.0 |
| @noble/hashes | MIT |
| pako | MIT and zlib |
| atob-lite | MIT |
| @wasm-os/mklfs | MIT |
| littlefs, included in @wasm-os/mklfs | BSD-3-Clause |

The installer uses the Latin regular Jacquard 24 and Jersey 25 webfonts by The
Soft Type Project Authors, licensed under the
[SIL Open Font License 1.1](web/fonts-OFL.txt).

Credits are in [web/notices.txt](web/notices.txt). The installer site and the
firmware download include the full license texts in `licenses.txt`.
