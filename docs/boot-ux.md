# Boot splash and game selector

`main/main.c` initializes a black display with its backlight off, presents the splash, then starts touch and mounts SD read-only and LittleFS. `main/game_catalog.c` searches `/sdcard/games` up to two directories deep for `EOBDATA3.PAK` (EOB1) and `LEVEL15.INF` (EOB2). The scan skips hidden entries, sorts directories and uses the first case-insensitive file match. An SD failure leaves both games unavailable, not a fatal boot error.

The splash remains for at least `CONFIG_BEHOLDER_SPLASH_MIN_MS` (default 1500 ms). Every boot reaches the selector; missing games are greyed out. Touch or Enter/Space on a highlighted tile activates it; Left/Right moves the highlight and `1`/`2` selects the corresponding tile. Sliding off cancels. A hold fills the frame over about 0.6 seconds and suppresses input to the game until release. The loading splash stays visible until the game's first frame. The Waveshare hides its battery gauge on splash screens and shows it on the selector only after a genuine reading.

## Boot artwork asset spec

Use project-original boot artwork, not publisher art or extracted game assets. `splash.png` and `selector.png` under `assets/boot/` are 320×200; `tile-<game id>.png` is 120×150. Use non-interlaced indexed PNGs (color type 3, 1/2/4/8-bit depth, at most 256 palette entries, no transparency). Each palette is independent and converted to RGB565. The board scales the 320×200 canvas to 1152×720 on Waveshare or 768×480 on Sunton with centered black bars.

| Region | Layout in source pixels |
|---|---|
| Splash | Art y 0–163; dark build-info band y 164–199 with lines at y 166, 177 and 188 (board, build/IDF, ScummVM credit). Do not bake these lines into the art. |
| Selector | Header y 0–25; tiles at x 28–147 and 172–291, y 31–180; 3 px frame outside. Keep y 186–199 dark for the tip at y 189. |
| Tile | Keep key detail inside x 6–113, y 6–143. For unavailable games the tile is greyed and its y 68–81 band is covered by the message. |

Firmware uses parchment `#F0E0B0` text, black shadows and banners, and gold `#E0B040`/`#705820` selection frames. The 5×8 console font is read from the vendored tree; only the boot converter substitutes its period glyph. Build identity comes from the source revision, vendor dirty state, toolchain pin and board, not baked-in labels.

### Tooling

```sh
python3 -m tools.boot_assets generate-c --asset-dir assets/boot \
  --font third_party/scummvm/graphics/fonts/consolefont.cpp --out /tmp/boot_assets_data.c
python3 -m tools.boot_assets placeholders --out-dir /tmp/boot-placeholders
```

Run in SBX with IDF exported. Never overwrite committed art with placeholders or check in generated arrays. CMake runs the converter automatically. Tile names match `main/game_catalog.c`; without tile art the selector renders a framed name. Run `test_boot_assets.py` and `test_boot_ui.py` for asset validation, layout and selector controls.

## Last save and quit semantics

### Selector continuation

`CONFIG_BEHOLDER_CONTINUE_LAST_SAVE` records every committed gameplay save (manual or autosave), after the engine first allows saving. Imports or title-screen writes do not count. `/scummvm-data/resume-<game id>` contains `game=`, `path=` and `save=`; updates use a temporary file, fsync and rename and skip unchanged contents. Continue uses the **most recently written** save, not the most recently loaded. The old shared `resume-save` remains a migration fallback for its own game; legacy `attempt=1` is ignored and `save=title` means no record.

- **Tap:** load the recorded save if the engine lists it, using a transient `save_slot`. If the record points to an unusable save, show a two-second notice and go to title without falling back or deleting the record. With no record, try the existing autosave, then start normally if there is none.
- **Hold:** start normally, regardless of record. With continuation disabled, both gestures start normally.
- **Quit:** in-game Quit goes to the original game title; the title's **Exit to DOS** restarts to the selector. Neither action removes records or saves.

### Periodic Game auto save

`CONFIG_BEHOLDER_GAME_AUTOSAVE` adds the **Camp > Preferences > Game auto save** control and custom timing, retry and messages. The application-wide `game_autosave` setting defaults to On, writes slot 999, and defaults to 120 seconds on Waveshare unless `autosave_period` overrides it. The game must allow saving; the port retries when gameplay permits rather than forcing a save in Camp, dialogs or menus. Off stops periodic writes only. Existing autosaves still load manually.

The gates are independent: continuation never reads the preference, and autosave never controls selector loading. Waveshare enables both; Sunton disables both customizations and leaves upstream autosave behavior alone. Replace the retired `CONFIG_BEHOLDER_RESUME_ON_BOOT` with both switches when migrating custom defaults that used it.

## Verification and troubleshooting

Run `test_resume_state.py`, `test_eob_autosave_preference.py`, `test_eob_title_exit.py` and `test_battery_status.py` as applicable. On authorized hardware using neutral saves, check missing data, tap/hold, manual saves with periodic saving Off, ordinary autosave, quit/reboot and a missing save record. Look for `boot splash:`, `game scan:`, `selected` and `last-save:` in the boot log. A repeated unusable load is bypassed with a hold; the next committed gameplay save repairs the record. Physically observe restart blanking: software **Exit to DOS** was observed without a flash on Waveshare; this does not establish that hardware reset or power removal is flash-free.
