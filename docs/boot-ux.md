# Boot splash and game selector (#71)

The firmware draws its own boot screens before ScummVM starts:

1. **No colour bars.** Both boards clear their framebuffers to black and keep the backlight off until the first intentional frame (the splash) is presented. The Waveshare also blanks the backlight before a software restart. A physical reset or power change can bypass this step. See [Waveshare restart blanking](build.md#waveshare-restart-blanking-87).
2. **Splash.** A project-owned "ESP of the Beholder" image with build info and a
   "Powered by ScummVM" credit, shown as soon as the display is ready.
3. **Game selector.** A touch-first screen listing the supported games (EOB1
   and EOB2). Games whose data is not found on the SD card are greyed out with
   a dark "Not found on SD card" banner across the tile. One centred tip under
   the tiles explains the two ways to start an available game: **tap** to
   continue its last save, **hold** (about 0.6 s, the gold frame fills) to
   start with its intro and title. Either shows the splash again with a
   loading cue and starts ScummVM on that game.

Every boot, including a reset or power cycle mid-game, waits at the selector.
See [Last save and quit semantics](#last-save-and-quit-semantics).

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
| Selection frame, and the filled part while holding | `#E0B040` gold |
| Unfilled part of the frame while holding | `#705820` dark gold |
| "Not found on SD card" banner | `#000000` with parchment text |
| Title of a game without tile art, when unavailable | `#A09080` |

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
  selected tile (x 25–150 or 169–294, y 28–183). While a tile is held, the
  frame fills clockwise from its top-left corner. Keep the background around
  the tiles plain enough for the gold frame to read.
- **Caption band: y 186–199.** The firmware centres one 8 px line across the
  whole width at y 189: `Tap to continue last save. Hold to start from title.` (or
  `Tap to start` on a board without selector continuation). It is omitted when no
  game is available. Keep this band dark and plain.
- **Unavailable banner:** a black band 14 px high across the middle of a
  greyed tile (y 99–112) with `Not found on SD card` centred in parchment.
- The rest of the background (x 0–24, 151–168, 295–319 between y 26 and 185)
  is decorative.

### Tile rules (120x150)

- The tile is box-art style: the game's title lettering and a key scene,
  reimagined in the project's style. The title lettering is art, not firmware
  text.
- **Safe zone:** keep lettering and key detail inside x 6–113, y 6–143 (6 px
  margin). The edges may be cropped visually by the frame on some panels.
- **Unavailable games:** the firmware draws the tile in greyscale at about 45%
  brightness and covers y 68–81 of the tile with the banner. Keep the title
  lettering out of that band and make sure it still reads greyed (strong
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
The converter overrides only `.` with a single baseline dot: the original
glyph is a three-row cross. This boot-only override applies to the selector
tip, build versions, loading ellipses and notices; glyph width, spacing,
centring and every other glyph stay unchanged. The vendored font and
ScummVM's own console rendering are not modified.

Checked on 2026-11-29: 24 focused converter/UI tests passed in SBX, including
the period override, unchanged other glyphs and exact centred tip. Host renders
also checked version numbers, loading ellipses and the unusable-save notice.
Waveshare debug source `ea816b16382c7823ba9a28c8fac22e60d392debf` was
app-only flashed after comparing partition tables; the write was verified and
LittleFS saves were preserved. The CRC-valid 1280x720 device selector capture
(`captures/period/selector.png`) shows normal periods in the unchanged tip.
The board was left at the selector with the serial port released. Loading and
notice text were checked off-device only; no game or save was altered.

Build info comes from the build, not the source tree, so it never dirties
provenance: `PROJECT_SOURCE_REV` (as for the manifest), `BOOT_VENDOR_DIRTY`
(1 when `PROJECT_VENDOR_DIRTY_PATHS_JSON` lists vendor paths), the ScummVM tag
from `config/toolchain.lock.json`, `esp_get_idf_version()`, the app build date
and `BOARD_NAME`.

Host tests: `tests/test_boot_assets.py` (converter), `tests/test_boot_ui.py`
(pure-C rendering, layout, hit-testing, greying, banner, tip, hold progress,
the tap/hold state machine and the game scan, compiled with the host
compiler), `tests/test_resume_state.py` (record format and the last-save
decision), `tests/test_eob_autosave_preference.py` (tap, hold, save recording,
setting and quit sequences through the backend code) and
`tests/test_battery_status.py` (gauge hiding).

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
5. The splash is held for at least `CONFIG_BEHOLDER_SPLASH_MIN_MS` (default
   1500 ms) from when it appeared, and the selector is shown. There is no
   resume shortcut past it.
6. After a game is chosen (`selected <id> at <dir> by tap|hold`), the splash is drawn
   again with "Loading <title>..." in place of the build info and the
   "Powered by ScummVM" credit kept (`loading splash: ESP_OK`). The canvas is
   freed and ScummVM starts with `--game=<id> --path=<dir>`.
7. The backend marks ScummVM's own launch splash (the orange logo and its
   600 ms hold) as already shown, and its graphics manager no longer presents
   blank frames on start-up, so the loading splash stays until the game's
   first frame. A tap continues the last save; a hold, or a tap with no save
   yet, plays the game's own intro. If the recorded last save cannot be
   loaded, the splash shows "Last save not found or unreadable / Opening the
   title..." for 2 s and the game opens at its title menu.

Battery gauge (Waveshare with `CONFIG_BEHOLDER_BATTERY_STATUS`): the first
reading needs five 2-second windows, about 10 s after the display starts, so
the splash appeared with an unknown-reading "?" before this change. Through
`board_display_set_status_mode()`, the splash and loading splash now hide the
gauge, the selector shows it only once a genuine reading exists (the selector
re-presents while idle when it arrives), and game frames show it as before,
including "?" while a reading is unknown. The Sunton ignores the mode.

Selector controls:

| Input | Action |
| --- | --- |
| Tap an available game (release within 0.6 s) | Continue its last save (start normally if it has none). |
| Hold an available game | The gold frame fills; at 0.6 s the game starts with its intro and title. Nothing reaches the game until the finger lifts. |
| Slide off the tile while pressing | Cancels; nothing launches. |
| Tap or hold a greyed game | Nothing happens (log: `<id> is not on the SD card`). |
| Left / Right | Move the highlight; a greyed game can be highlighted but not launched. |
| Return, keypad Enter, Space | Like touch on the highlighted game: a quick press taps, holding the key holds. |
| `1` / `2` | Like touch on that game, if it is available. |

Without `CONFIG_BEHOLDER_CONTINUE_LAST_SAVE` (the Sunton default) the tip reads
"Tap to start" and tap and hold both start the game normally.

The highlight starts on the first available game. With no game found, the
selector stays up showing both games greyed out; insert the card and reset.

## Last save and quit semantics

### Selector continuation (#71)

`CONFIG_BEHOLDER_CONTINUE_LAST_SAVE` enables last-save tracking and selector
continuation, independently of periodic autosaving
(`CONFIG_BEHOLDER_GAME_AUTOSAVE`). Neither switch depends on the other.
Waveshare enables both; Sunton keeps both off. When migrating custom defaults,
replace the retired `CONFIG_BEHOLDER_RESUME_ON_BOOT=y` with both new switches
to preserve its old feature set. The fresh-config build helper does not reuse
an older generated sdkconfig.

With selector continuation enabled, each game has its own
record, `/scummvm-data/resume-<game id>`, with the lines `game=`, `path=` and
`save=`. The backend rewrites it whenever a save is committed during
gameplay, that is, after the engine first allows saving: manual saves in any
slot and autosaves (slot 999) alike. The record therefore names the **most
recently written** gameplay save, not the last one loaded. Saves made before
gameplay (such as a Quick Start Party import, or after returning to the
title) are ignored. Nothing deletes records, saves or autosaves.

Records from earlier firmware keep working: a #71 v2 `attempt=1` line is read
and ignored (and dropped on the next write), and the shared #68 record
`/scummvm-data/resume-save` is still read for the game it names while that
game has no record of its own. A `save=title` marker (written by earlier
firmware when Game auto save was toggled) counts as no record.

A **hold** always starts the game normally. A **tap** runs `resume_decide()`
(`main/resume_state.c`) between engine construction and `Engine::run()`:

| Situation | Log (`last-save: <game>: ...`) | Result |
| --- | --- | --- |
| Record names a readable save of this game | `continuing the last save (<save>)` | Loads it |
| Record names a save that is missing, unreadable (not listed by the engine) or for another target | `last save is missing or unreadable; opening the title (<save>)` | 2 s notice on the splash, then the title menu (no intro); record kept |
| No usable record, readable autosave | `no last-save record; continuing the autosave (<save>)` | Loads the autosave (migration) |
| No record and no autosave | `no save to continue; starting normally (-)` | Intro and title |

There are no silent skips: every tap tries the recorded save again, including
after a crash or a reset during loading. Hold is the way past a save the
player does not want. A present but unusable record shows the notice rather
than falling back to the autosave, so the player knows the last save was not
the one loaded.

### Periodic Game auto save (#68)

`CONFIG_BEHOLDER_GAME_AUTOSAVE` offers the Game auto save preference and
configures its interval, retry and success messages. It does not enable
last-save tracking or selector loading. Game auto save (EOB Options) only
controls periodic autosaving: On (default)
autosaves every `CONFIG_BEHOLDER_AUTOSAVE_PERIOD_S`; Off stops it. Either way,
manual saves are recorded and a tap continues the last one. Toggling the
setting no longer changes the record. The features interact only through
ordinary saves: an autosave, like a manual save, becomes the last written
gameplay save when continuation is enabled. Selector continuation still
works with the autosave feature disabled; periodic autosaving still works
with continuation disabled. Existing autosaves remain manually loadable.
See [the independent feature guides](build.md#periodic-game-auto-save-68)
for save safety, configuration, host checks and hardware limits.

### Expected and observed behaviour

"Host" names the fixture in `tests/test_eob_autosave_preference.py` (P),
`tests/test_resume_state.py` (R) or `tests/test_boot_ui.py` (U) that runs the
production code for that case. "Hardware" is what has been observed on the
Waveshare. A dash means not yet observed on hardware.

Greg reported on 2026-11-29 that the v3 selector UX looks great and functions
well on the Waveshare. This is general hands-on confirmation, not evidence
that each edge case below was exercised; the wording correction came later.

| Case | Expected | Host | Hardware |
| --- | --- | --- | --- |
| Cold boot or reset | Torchgate splash (no gauge), then the selector | n/a | v2 serial check: reset → splash → selector, real gauge while idle |
| Tap, record names a usable save (manual or autosave) | Loads that save | P `tap_continues_the_last_written_save...`, R `decision_matrix` | - |
| Hold, any record | Intro and title; record kept | P `hold_starts_normally...` | - |
| Tap, no record, readable autosave | Loads the autosave | P `migration_uses_an_existing_autosave`, R | - |
| Tap, no save at all | Intro and title | P `no_save_yet_starts_normally`, R | - |
| Tap, recorded save missing or unreadable | Notice, then the title menu; record kept, autosave not substituted | P `missing_or_unreadable...`, R | - |
| Tap, record names another target's save | Notice, then the title menu | P `save_named_for_another_target...` | - |
| Tap the other game while one game has a record | That game's own record or autosave only | P `records_are_per_game...` | - (EOB2 data not on the card) |
| Manual save with Game auto save Off, reset, tap | Loads the manual save; no periodic autosave | P `saves_are_recorded_whatever...` | - |
| Toggle Game auto save Off/On | Record unchanged; tap still continues the last save | P `toggling_game_auto_save_keeps...` | - |
| Tap/hold with Game auto save Off and On | Same tap, hold and manual-save recording in both states; only the autosave interval differs (0 / period) | P `selector_loading_is_the_same_with_game_auto_save_off_or_on` | - |
| Reset or power cycle during play | Selector; tap continues the last written save | P `tap_continues...` | - |
| Reset while a save is loading, or a crash | Selector; tap tries the same save again, hold starts normally | P `every_tap_tries_the_save_again` | - |
| Title menu "Exit to DOS" | Restart into the selector; record and saves kept | n/a | Greg confirmed: restarts to the selector |
| Camp → Game → Exit → Yes | The game's own title in-process, without reloading a save | P `camp_exit_keeps_the_record...` | Serial check (#71 v1): returned to the title |
| Reset after a camp exit, tap | Continues the last gameplay save | P `camp_exit_keeps_the_record...` | - |
| Save before gameplay (Quick Start Party import, title) | Not recorded | P `saves_before_gameplay...` | - |
| Explicit manual load from the Load menu | That save plays; the record follows the next committed save | P `tap_continues...` | - |
| Press then slide off a tile | Nothing launches | U `press_distinguishes...` | - |
| Absent game (greyed) | Banner; tap and hold do nothing; logs `<id> is not on the SD card` | U `selector_greys_missing...`, `press_distinguishes...` | Serial check (#71 v1): EOB2 tap did not launch |
| EOB2 launch | Same as EOB1 | Catalogue and scan only | Greg (2026-11-29): boots, imports the SD save, loads it and plays (short sample) |

## Hands-on check

Greg's short check on the Waveshare (then optionally the Sunton), with only
EOB1 on the card:

1. Cold boot: no colour bars; black, then the splash with build info and no
   battery gauge; after about 1.5 s, the selector shows EOB1 available, EOB2
   greyed with a dark "Not found on SD card" banner, and one tip at the
   bottom: "Tap to continue last save. Hold to start from title."
2. Tap and hold EOB2: nothing happens. Press EOB1 and slide off: nothing
   launches.
3. Hold EOB1: the gold frame fills in about 0.6 s, then "Loading Eye of the
   Beholder..." and the intro (no orange ScummVM logo).
4. Make a manual save in any slot, then Exit to DOS (or unplug and replug).
   Tap EOB1: that manual save loads, not an older autosave.
5. Camp → Game → Exit → Yes: the EOB title, without reloading a save.

Off-device (#71 v3, source `3281bcb5ca05bbbf403886cd1968f663e1755531`): 250
host tests passed in SBX and both debug board builds succeeded.

**Waveshare serial check, #71 v3 (2026-11-29):** app SHA-256
`6398ab7157a6a3febda682aeb65ccb742651f08e5bceb9e96ccc3a7d5f790a15`, written
app-only at `0x10000` after the installed partition table matched (read at
115200; 460800 was corrupt). The boot log reported source `3281bcb5ca05`,
the splash at 624 ms after display start and 1 of 2 games found in 4 ms; the
first battery reading arrived at 10477 ms. A CRC-validated capture of the
idle selector shows EOB2 greyed with the "Not found on SD card" banner, the
single tip and the real gauge. An injected 900 ms hold on EOB1 did not launch:
a physical touch on empty space at the top right arrived 120 ms after the
injected press and cancelled it, as designed, and further physical touches
followed. Device input stopped there because someone was using the board, so
that serial check did not verify tap or hold launches.

Off-device (#71 v2, source `2af4148ffaede020cf4795630b59602a226b9146`): 247
host tests passed in SBX and both debug board builds succeeded.

**Waveshare serial check, #71 v2 (2026-11-29):** app SHA-256
`28205b006e212e028875a9aeaf7ecf5936bbf0229755357160a86fca3c2124d2`, written
app-only at `0x10000` after the installed partition table matched (host
esptool 4.7.0 could detect the P4 v3.2 but not read its flash; 4.14.0 in a
temporary venv did). After a reset, the splash appeared at 2617 ms uptime and
the scan found 1 of 2 games. The first battery reading arrived at 10477 ms;
a CRC-validated capture of the idle selector then showed the full gauge, not
"?". Key `1` selected EOB1: the log showed `loading splash: ESP_OK`, then
`resume: eob: no resume save (-); starting with the intro`. The previous
firmware's title Exit had removed the old shared record. The `kyra.dat`
checksum passed, and the intro and title followed. A gameplay autosave
followed by a reset and reselection was not checked: a physical touch during
the check showed someone was using the board, so device input stopped. That
row stays covered by host fixtures only.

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

- On the Waveshare, Greg saw a shorter flash on **Exit to DOS** but a clean hardware Reset with the first backlight fix (`2e24397608b`). The [panel-off follow-up](build.md#waveshare-restart-blanking-87) needs a new visual check. A successful splash or selector capture cannot rule out a brief teal flash.
- Greg confirmed the v3 UX works well, but individual matrix edge cases,
  precise physical hold timing, and Sunton hardware behavior remain
  unverified.
- EOB2 on the Waveshare: on 2026-11-29 Greg reported that, with DOS EOB2
  data on the card, it "boots, imports the on sd save file, loads the save,
  and plays". This is his short sample, not validation of the EOB2 rows in
  the matrix above, EOB2 continuation, autosave or sustained play. The full-
  screen flash he saw in that sample is tracked separately as #81.
- The hand-off from the loading splash to the game's first frame has not been
  watched on a physical panel; framebuffer captures cannot show a brief black
  or partial frame.
- Splash and selector timing on hardware has not been measured independently
  of serial capture; the P4 scan timing above is one observation.
- EOB2 detection uses `LEVEL15.INF` from the DOS releases. Other releases have
  not been checked.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| Black screen, backlight off | The first present failed. Look for `boot splash:` and `present failed` in the log. |
| A game you have is greyed | Its marker file must be within two directory levels of `/sdcard/games`, and must be a file, not a directory. Check the `game scan` log line. |
| A tap starts the intro instead of continuing | Read the `last-save: <game>: ...` log line: `no save to continue` means no gameplay save has been written for that game yet, and a hold also starts normally (look for `by hold` in the `selected` line). |
| A tap shows "Last save not found or unreadable" | The record names a save the engine no longer lists. Load another save from the title's Load menu; the next gameplay save fixes the record. |
| A tap loads a save that then fails to start | Every tap retries it; hold the tile to start normally and load another save from the menu. |
| The battery gauge never appears on the selector | No genuine reading yet: the sampler logs `level=` once ready. The selector shows nothing rather than "?". |
| The build fails converting assets | The converter names the PNG and the rule it broke; see the spec above. |
