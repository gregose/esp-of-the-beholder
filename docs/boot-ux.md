# Boot splash and game selector (#71)

The firmware draws its own boot screens before ScummVM starts:

1. **No colour bars.** Both boards clear their framebuffers to black and keep the
   backlight off until the first intentional frame (the splash) is presented.
2. **Splash.** A project-owned "ESP of the Beholder" image with build info and a
   "Powered by ScummVM" credit, shown as soon as the display is ready.
3. **Game selector.** A touch-first screen listing the supported games (EOB1
   and EOB2). Each found game is captioned "Tap to enter"; games whose data is
   not found on the SD card are greyed out with "Not found on SD card". Tapping
   an available game starts ScummVM on that game.

A resume record (#68) still skips the selector. A deliberate quit
(title menu Quit) clears the resume record and restarts to the selector.

## Boot artwork asset spec

All artwork is **project-original**. Never commit official box art, publisher
logos, game screenshots or anything extracted from game files. Greg's
`games/` directory on the SD card is read-only user data.

### Files

| File | Size (px) | Purpose |
|---|---|---|
| `assets/boot/splash.png` | 320x200 | Boot splash: "Torchgate" art, title centred on the plaque |
| `assets/boot/selector.png` | 320x200 | Selector background, incl. header art |
| `assets/boot/tile-eob.png` | 120x150 | EOB1 tile ("Eye of the Beholder"), "The original pair" set |
| `assets/boot/tile-eob2.png` | 120x150 | EOB2 tile ("Eye of the Beholder II"), "The original pair" set |

The committed files are the final project-original art selected by Greg
("Torchgate" splash and "The original pair" tiles). Unselected concepts are
not kept in the repository.

Tile file names use the ScummVM game id (`tile-<gameid>.png`). A future game
adds `tile-<gameid>.png` plus one row in the game table
(`main/game_catalog.c`). Swapping art means replacing the committed PNGs only;
the build converts them (see [Tooling](#tooling)).

### Pixel format and palette rules

- Exact sizes above, non-interlaced PNG.
- **Indexed colour only:** PNG colour type 3 with a `PLTE` of at most 256
  entries (bit depth 1, 2, 4 or 8). RGB, RGBA and greyscale PNGs are rejected;
  export with an indexed/palette mode. No transparency: a `tRNS` chunk is
  allowed only if every entry is 255.
- Each PNG has its own palette; files do not need to share one.
- The build converts every colour to RGB565 (5/6/5 bits). Colours that differ
  only in their low bits merge, so avoid subtle gradients that rely on them.
- The screens are drawn in game coordinates (320x200) and scaled by the board
  with the game's placement: 1152x720 centred on the Waveshare's 1280x720
  landscape surface, 768x480 on the Sunton's 800x480 panel. Black letterbox
  bars fill the rest. Nearest-neighbour scaling (3.6x and 2.4x) makes uneven
  pixel widths, so prefer pixel-art shapes at least 2 px wide.

### Firmware-drawn colours

The firmware draws text, frames and grey-outs with these fixed colours. Pick
backgrounds that contrast with them:

| Use | RGB |
|---|---|
| Text (build info, captions) | `#F0E0B0` parchment |
| Text shadow (1 px right/down) | `#000000` |
| Selection frame | `#E0B040` gold |
| Unavailable caption | `#A09080` |

### Splash layout (320x200)

- Art area: y 0–163. Put the "ESP of the Beholder" logo and boot art here.
- **Build-info band: y 164–199 (36 px), full width.** Keep it dark (for
  example below 25% luminance) and low-detail. The firmware draws three
  centred lines of 5x8 text at y 166, 177 and 188:
  1. board name, e.g. `Waveshare ESP32-P4-WIFI6-Touch-LCD-5`;
  2. `build <rev12>[ vendor-dirty] <YYYY-MM-DD> IDF <version>`;
  3. `Powered by ScummVM <tag>`.
  Lines are at most 64 characters (5 px advance).
- Do not draw build info, version numbers or the ScummVM credit into the art.

### Selector layout (320x200)

- **Header art: y 0–25.** Title lettering for the selector ("Choose your
  quest" or similar) belongs in the art; the firmware draws nothing here.
- **Tile slots** (art from `tile-<gameid>.png`, 120x150 each):
  - slot 1 at x 28–147, y 31–180;
  - slot 2 at x 172–291, y 31–180.
- **Selection frame:** 3 px wide, drawn by the firmware just outside the
  selected tile (x 25–150 or 169–294, y 28–183). Keep the background around
  the tiles plain enough for the gold frame to read.
- **Caption band: y 186–199.** The firmware centres one 8 px line under each
  tile at y 189: `Tap to enter` for a found game, or `Not found on SD card`
  in the unavailable colour. Keep this band dark and plain.
- The rest of the background (x 0–24, 151–168, 295–319 between y 26 and 185)
  is decorative.

### Tile rules (120x150)

- The tile is box-art style: the game's title lettering and a key scene,
  reimagined in the project's style. The title lettering is art, not firmware
  text.
- **Safe zone:** keep lettering and key detail inside x 6–113, y 6–143 (6 px
  margin). The edges may be cropped visually by the frame on some panels.
- **Unavailable games:** the firmware draws the tile in greyscale at about 45%
  brightness. Make sure the title lettering still reads in that state (strong
  luminance contrast, not colour-only contrast).

### Placeholders

The programmatic placeholders (flat colours and the 5x8 bitmap font) remain
available for testing the pipeline or for a new game before its art exists.
Write them to a scratch directory, not over the committed art:

```sh
python3 -m tools.boot_assets placeholders --out-dir /tmp/boot-placeholders
```

Replacing art needs no code change: overwrite the committed PNG with an
indexed PNG that meets this spec and rebuild.

## Tooling

`tools/boot_assets.py` is the only converter; do not hand-write arrays.

| Command | Purpose |
| --- | --- |
| `python3 -m tools.boot_assets generate-c --asset-dir assets/boot --font third_party/scummvm/graphics/fonts/consolefont.cpp --out <file.c>` | Validates the PNGs against this spec and writes the C arrays. The build runs it (`main/CMakeLists.txt`) into `build/esp-idf/main/boot_assets_data.c`; nothing generated is committed. |
| `python3 -m tools.boot_assets placeholders --out-dir <scratch dir>` | Writes placeholder PNGs (would overwrite the final art if pointed at `assets/boot`). |

The converter fails, naming the file and the reason, on a wrong size, more than
256 palette entries, a non-indexed (RGB, RGBA or greyscale) or interlaced PNG, a missing file or an unknown
tile name. Tile PNGs are matched to games by name: `tile-<game id>.png`, where
`<game id>` is the id in `main/game_catalog.c`. A game without a tile shows a
plain framed panel with its name.

The font is ScummVM's 5x8 console font, read from the vendored source at build
time, so the splash and selector never depend on ScummVM being initialised.

Build info comes from the build, not the source tree, so it never dirties
provenance: `PROJECT_SOURCE_REV` (as for the manifest), `BOOT_VENDOR_DIRTY`
(1 when `PROJECT_VENDOR_DIRTY_PATHS_JSON` lists vendor paths), the ScummVM tag
from `config/toolchain.lock.json`, `esp_get_idf_version()`, the app build date
and `BOARD_NAME`.

Host tests: `tests/test_boot_assets.py` (converter), `tests/test_boot_ui.py`
(pure-C rendering, layout, hit-testing, greying and the game scan, compiled
with the host compiler) and `tests/test_resume_state.py` (record format).

## Boot flow

`main/main.c`:

1. The display initialises with the backlight off and black framebuffers.
2. The splash is drawn and presented. The first successful present turns the
   backlight on. Log: `boot splash: ESP_OK at N ms`.
3. Touch, SD (read-only) and LittleFS are mounted. An SD failure is not fatal:
   every game then shows as not found.
4. `/sdcard/games` is scanned up to two directories deep for each game's
   marker file (`EOBDATA3.PAK` for EOB1, `LEVEL15.INF` for EOB2). Hidden
   entries are skipped, names match case-insensitively, subdirectories are
   visited in sorted order and the first match wins. Log:
   `game scan: F/N found in N ms`.
5. When `CONFIG_BEHOLDER_RESUME` is on and the resume record names a catalogue
   game that is present, that game starts directly (record path preferred).
   Log: `resuming <game> (<save>) from <path>`.
6. Otherwise the splash is held for at least
   `CONFIG_BEHOLDER_SPLASH_MIN_MS` (default 1500 ms) from when it appeared,
   and the selector is shown.
7. The canvas is freed and ScummVM starts with `--game=<id> --path=<dir>`.
   Log: `selected <id> at <dir>`.

Selector controls:

| Input | Action |
| --- | --- |
| Tap an available game | Press highlights it; releasing on the same game launches it. |
| Tap a greyed game | Nothing happens; it stays labelled "Not found on SD card". |
| Left / Right | Move the highlight; a greyed game can be highlighted but not launched. |
| Return, keypad Enter, Space | Launch the highlighted game. |
| `1` / `2` | Launch that game if it is available. |

The highlight starts on the first available game. With no game found, the
selector stays up showing both games greyed out; insert the card and reset.

## Resume and quit semantics

The record at `/scummvm-data/resume-save` now has three lines
(`game=`, `path=`, `save=`). The legacy single-line form reads as game `eob`
with no path. A record for a game that is no longer on the card is ignored, and
the selector is shown.

| Event | Record | Next boot |
| --- | --- | --- |
| Autosave or manual save during play | `save=<slot file>` | Resumes that game at that save. |
| Camp → Quit Game → Yes (`CONFIG_BEHOLDER_QUIT_TO_TITLE`, Waveshare) | `save=title` | Back to that game's title in-process; a power cycle opens that game's title without the intro. |
| Title menu Quit, party death then cancel, Return to Launcher | cleared | The device restarts into the selector. Saves and autosaves stay on flash. |

Leaving gameplay for the selector therefore takes two steps on the Waveshare:
Camp → Quit Game, then Quit on the title menu. On the Sunton (no in-process
quit to title), Camp → Quit Game goes straight to the selector. This replaces
the Sunton's previous drop into ScummVM's launcher.

## Hands-on check

Greg's short check on the Waveshare (then optionally the Sunton), with only
EOB1 on the card:

1. Cold boot: no colour bars; black, then the splash with build info; after
   about 1.5 s, the selector shows EOB1 available and EOB2 greyed with
   "Not found on SD card".
2. Tap EOB2: nothing happens. Tap EOB1: the game starts with its intro.
3. Camp → Quit Game → Yes, then Quit on the title: the device restarts into the
   selector. Load in EOB1 still lists "Autosave" and the manual saves.
4. Play until an autosave, then unplug and replug: the selector is skipped and
   the game resumes.

Off-device: 235 host tests passed in SBX and both debug board builds succeeded.

**Waveshare serial check (2026-11-29):** Source
`7236cef3929c7ab981727da502a1fa4d916ea3bb`, app SHA-256
`21262a266996c542f832ad1b4942c7441ac01814b0b6b68aa90c924292695609`.
The installed partition table matched and esptool verified an app-only flash;
the flash did not erase LittleFS or write the SD card. Boot identified the
revision, mounted the card read-only, scanned one of two games in 4 ms and
resumed the existing EOB1 save. A serial-injected Camp → Quit Game → Yes
returned to the title. Title Exit initially exposed a launcher bug; after the
fix and reflash, it restarted to the selector. A serial tap on missing EOB2
did not launch; a tap on EOB1 launched its intro and passed the `kyra.dat`
checksum. Exiting its title returned to the selector. CRC-validated 1280x720
framebuffer captures show the splash and selector; they do not prove physical
panel stability or physical touch. The board was left at the selector.

## Unverified

- Greg's hands-on check, physical touch, and Sunton hardware behavior remain
  unverified. EOB2 was not on the card, so launching it was not tested.
- ScummVM's graphics initialisation presents a blank frame, so a short black
  frame may appear between the selector and ScummVM's logo.
- Splash and selector timing on hardware has not been measured independently
  of serial capture; the P4 scan timing above is one observation.
- EOB2 detection uses `LEVEL15.INF` from the DOS releases. Other releases have
  not been checked.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| Black screen, backlight off | The first present failed. Look for `boot splash:` and `present failed` in the log. |
| A game you have is greyed | Its marker file must be within two directory levels of `/sdcard/games`, and must be a file, not a directory. Check the `game scan` log line. |
| The selector is skipped | A resume record exists. Quit from the title menu to clear it. |
| The build fails converting assets | The converter names the PNG and the rule it broke; see the spec above. |
