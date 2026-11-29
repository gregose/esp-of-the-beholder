# Boot splash and game selector (#71)

The firmware draws its own boot screens before ScummVM starts:

1. **No colour bars.** Both boards clear their framebuffers to black and keep the
   backlight off until the first intentional frame (the splash) is presented.
2. **Splash.** A project-owned "ESP of the Beholder" image with build info and a
   "Powered by ScummVM" credit, shown as soon as the display is ready.
3. **Game selector.** A touch-first screen listing the supported games (EOB1
   and EOB2). Each found game is captioned "Tap to enter"; games whose data is
   not found on the SD card are greyed out with "Not found on SD card". Tapping
   an available game shows the splash again with a loading cue and starts
   ScummVM on that game.

Every boot, including a reset or power cycle mid-game, waits at the selector.
Choosing a game decides whether it resumes its autosave (#68); see
[Resume and quit semantics](#resume-and-quit-semantics).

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
with the host compiler), `tests/test_resume_state.py` (record format and the
resume decision), `tests/test_eob_autosave_preference.py` (selection, resume,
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
6. After a game is chosen (`selected <id> at <dir>`), the splash is drawn
   again with "Loading <title>..." in place of the build info and the
   "Powered by ScummVM" credit kept (`loading splash: ESP_OK`). The canvas is
   freed and ScummVM starts with `--game=<id> --path=<dir>`.
7. The backend marks ScummVM's own launch splash (the orange logo and its
   600 ms hold) as already shown, and its graphics manager no longer presents
   blank frames on start-up, so the loading splash stays until the game's
   first frame. The game's own intro then plays unless the game resumes.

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
| Tap an available game | Press highlights it; releasing on the same game launches it. |
| Tap a greyed game | Nothing happens; it stays labelled "Not found on SD card". |
| Left / Right | Move the highlight; a greyed game can be highlighted but not launched. |
| Return, keypad Enter, Space | Launch the highlighted game. |
| `1` / `2` | Launch that game if it is available. |

The highlight starts on the first available game. With no game found, the
selector stays up showing both games greyed out; insert the card and reset.

## Resume and quit semantics

With `CONFIG_BEHOLDER_RESUME_ON_BOOT` (Waveshare), each game has its own
record, `/scummvm-data/resume-<game id>`, with the lines `game=`, `path=`,
`save=` and, while a resume is being attempted, `attempt=1`. The backend writes
it whenever a save (autosave slot 999 or a manual save) is committed during
gameplay, that is, after the engine first allows saving. Before per-game
records, all games shared `/scummvm-data/resume-save`; it is still read, but
only for the game it names and only while that game has no record of its own.
Nothing deletes records, saves or autosaves.

When a game is chosen in the selector, `resume_decide()`
(`main/resume_state.c`) runs between engine construction and `Engine::run()`.
The checks run in this order. The first match decides, and only the last
loads a save:

| Check | Log (`resume: <game>: ...`) | Result |
| --- | --- | --- |
| Game auto save is Off | `game auto save is off` | Intro and title |
| No readable record for this game | `no resume save` | Intro and title |
| Legacy record names another game | `resume save belongs to another game` | Intro and title |
| Record is `save=title` (auto save toggled since the last save) | `no resume save since auto save was toggled` | Intro and title |
| Record has `attempt=1` | `previous resume did not reach gameplay` | Intro and title, once |
| Boot followed a panic or watchdog reset | `boot followed a crash` | Intro and title, record kept |
| Save missing, unreadable (not listed by the engine) or named for another target | `resume save is missing or unreadable` | Intro and title |
| Otherwise | `resuming <save> (slot N)` | Loads the save |

Before loading, the record is rewritten with `attempt=1`. If that write fails,
the game starts normally instead. When the engine next allows saving
(`<save> reached gameplay`), the marker is removed. A load that fails (a fatal
error) or a power cut before gameplay therefore leaves `attempt=1`: the next
selection starts normally instead of looping, and the save stays in the Load
menu. The next save committed during gameplay replaces the record and makes
it resumable again.

Game auto save (EOB Options) semantics: On (default) autosaves every
`CONFIG_BEHOLDER_AUTOSAVE_PERIOD_S` and resumes at selection; Off disables
autosaves, recording and resuming, and leaves the record untouched. Toggling
it in-game writes `save=title` for that game, so switching back On never
resurrects an older save. Before #71 v2, Off opened the title without the
intro; now every non-resume start plays the game's normal intro.

### Expected and observed behaviour

"Host" names the fixture in `tests/test_eob_autosave_preference.py` (P) or
`tests/test_resume_state.py` (R) that runs the production code for that case.
"Hardware" is what has been observed on the Waveshare. A dash means not yet
observed on hardware.

| Case | Expected | Host | Hardware |
| --- | --- | --- | --- |
| Cold boot or reset | Torchgate splash (no gauge), then the selector | n/a | v2 serial check: reset → splash → selector, real gauge while idle |
| Reset or power cycle after an autosave | Selector; choosing that game resumes the autosave | P `on_with_usable_autosave...` | - (v2 not yet checked) |
| Title menu "Exit to DOS" | Restart into the selector; record and saves kept | n/a | Greg confirmed: restarts to the selector |
| Camp → Game → Exit → Yes | The game's own title in-process, without reloading the autosave | P `camp_exit_does_not_reload...` | Serial check (#71 v1): returned to the title |
| Reset after a camp exit | Selector; choosing the game re-evaluates and resumes its latest gameplay save | P `camp_exit_does_not_reload...` | - |
| Select a game, On, usable autosave | Resume it | P, R `decision_matrix` | - (v2 not yet checked) |
| Select a game, On, no record | Intro and title | R `decision_matrix` | v2 serial check: `no resume save`, intro played |
| Select a game, On, save missing or unreadable | Intro and title; record kept | P `missing_or_unreadable...`, R | - |
| Select a game, On, record names another game's save | Intro and title | P `save_named_for_another_target...`, P `legacy_record...` | - |
| Select the other game while one game has a record | That game's own record only | P `records_are_per_game` | - (EOB2 data not on the card) |
| Select a game, Off, any record | Intro and title; record unchanged | P `off_starts_normally...`, R | - |
| Toggle Off then On, reset, select | Intro and title until a new save | P `reenable_starts_new_period...` | #68: verified for the old title marker |
| Resume fails or loses power before gameplay | Next selection starts normally (no loop); a later save re-arms resume | P `failed_resume_is_not_retried...` | - |
| Reset after a panic or watchdog | Intro and title once; record kept | P `crash_reset_skips_one_resume...` | - |
| Explicit manual load from the Load menu | That save plays; the record follows the next committed save | P `manual_save_from_gameplay...` | - |
| Absent game (greyed) | Tap does nothing; logs `<id> is not on the SD card` | `tests/test_boot_ui.py` (greying, hit-test) | Serial check (#71 v1): EOB2 tap did not launch |
| EOB2 launch | Same as EOB1 | Catalogue and scan only | Unverified: EOB2 data is not on the card |

## Hands-on check

Greg's short check on the Waveshare (then optionally the Sunton), with only
EOB1 on the card:

1. Cold boot: no colour bars; black, then the splash with build info and no
   battery gauge; after about 1.5 s, the selector shows EOB1 available and
   EOB2 greyed with "Not found on SD card". Leave it idle: the gauge appears
   about 10 s after power-on once a reading exists.
2. Tap EOB2: nothing happens. Tap EOB1: the splash shows "Loading Eye of the
   Beholder..." with no orange ScummVM logo, then the game resumes its
   autosave (or plays its intro when there is none).
3. Camp → Game → Exit → Yes: the EOB title, without reloading the autosave.
   Exit to DOS: the device restarts into the selector.
4. Play until an autosave, then unplug and replug: the selector appears;
   tapping EOB1 resumes the autosave.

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

- Greg's hands-on check, physical touch, and Sunton hardware behavior remain
  unverified. EOB2 was not on the card, so launching it was not tested.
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
| A game starts with its intro instead of resuming | Read the `resume: <game>: ...` log line; the table above lists each reason. After `previous resume did not reach gameplay`, play until the next autosave to re-arm it. |
| The battery gauge never appears on the selector | No genuine reading yet: the sampler logs `level=` once ready. The selector shows nothing rather than "?". |
| The build fails converting assets | The converter names the PNG and the rule it broke; see the spec above. |
