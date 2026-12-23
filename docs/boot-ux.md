# Boot splash and game selector

`main/main.c` initializes a black display with its backlight off, presents the splash, then starts touch, mounts the SD card and LittleFS and prepares the [save folder](#where-saves-live). `main/game_catalog.c` searches `/sdcard/games` up to two directories deep for `EOBDATA3.PAK` (EOB1) and `LEVEL15.INF` (EOB2). The scan skips hidden entries, sorts directories and uses the first case-insensitive file match. An SD failure leaves both games unavailable, not a fatal boot error.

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

`CONFIG_BEHOLDER_CONTINUE_LAST_SAVE` records every committed gameplay save (manual or autosave), after the engine first allows saving. Imports or title-screen writes do not count. `/sdcard/beholder/saves/resume-<game id>` contains `game=`, `path=` and `save=`; updates use the [safe save write](#where-saves-live) and skip unchanged contents. Continue uses the **most recently written** save, not the most recently loaded. The old shared `/scummvm-data/resume-save` remains a migration fallback for its own game; legacy `attempt=1` is ignored and `save=title` means no record.

- **Tap:** load the recorded save if the engine lists it, using a transient `save_slot`. If the record points to an unusable save, show a two-second notice and go to title without falling back or deleting the record. With no record, try the existing autosave, then start normally if there is none.
- **Hold:** start normally, regardless of record. With continuation disabled, both gestures start normally.
- **Quit:** in-game Quit goes to the original game title; the title's **Exit to DOS** restarts to the selector. Neither action removes records or saves.

### Periodic Game auto save

`CONFIG_BEHOLDER_GAME_AUTOSAVE` adds the **Camp > Preferences > Game auto save** control and custom timing, retry and messages. The application-wide `game_autosave` setting defaults to On, writes slot 999, and defaults to 120 seconds on Waveshare unless `autosave_period` overrides it. The game must allow saving; the port retries when gameplay permits rather than forcing a save in Camp, dialogs or menus. Off stops periodic writes only. Existing autosaves still load manually.

The gates are independent: continuation never reads the preference, and autosave never controls selector loading. Waveshare enables both; Sunton disables both customizations and leaves upstream autosave behavior alone. Replace the retired `CONFIG_BEHOLDER_RESUME_ON_BOOT` with both switches when migrating custom defaults that used it.

## Where saves live

Saves are on the microSD card in `beholder/saves/`, next to `games/` (#83). Both games share the folder: EOB saves are `eob.000` to `eob.999`, EOB II saves are `eob2.000` to `eob2.999`, the Autosave is slot 999 and an EOB I final save for party transfer is `eob.fin`. The selector's `resume-eob` and `resume-eob2` records sit beside them. Settings (`scummvm.ini`, `kyra.dat` and preferences) stay on the handheld's internal flash.

- **Write policy.** `main/save_storage.c` decides every firmware write: only `/sdcard/beholder/` on the card and `/scummvm-data` internally. ScummVM's filesystem layer (`main/posixesp-fs-factory.cpp`) applies the same rule to every node it creates, so `games/` and the rest of the card stay read-only. The SD driver is writable at the block level; the rule lives in firmware, not the card.
- **Safe writes.** A save is written to `<file>.tmp`, synced and closed, then renamed to `<file>.new` to mark it complete. The previous `<file>` becomes `<file>.bak`, then `<file>.new` becomes `<file>`. FAT cannot rename over a file, so this is done in steps. At boot, a complete `<file>.new` is published and an incomplete `<file>.tmp` deleted. A `.bak` is never restored automatically; copy it over the save by hand to go back one version. Deleting a save in the game also deletes its `.bak`. FAT renames are not atomic; a power cut inside a rename can, rarely, leave a card that needs a computer's disk check.
- **No fallback.** Without a writable card the save folder is missing and saving fails: a manual save shows the game's save error, and with the Waveshare's autosave message an autosave shows **Autosave failed: check SD card**. Nothing is written to internal flash.
- **First boot after the update.** Saves and per-game `resume-*` records in `/scummvm-data/saves` and `/scummvm-data` are copied to the card once. A file with the same name already on the card is kept. `/scummvm-data/saves-moved-to-sd` marks completion; without a card, or after a failed copy, the copy is retried at the next boot. The originals remain on internal flash for this release.

### EOB II party transfer and original saves

Starting a new EOB II game offers **transfer party** from EOB I using the stock dialog, by touch. When EOB II starts, the backend (`configureSaveSharing` in `main/scummvm_backend.cpp`) registers an unsaved `eob` target. The dialog then offers `eob.fin`, which EOB I writes after its ending, and the ordinary EOB I save slots in the shared folder; EOB I does not need to have run on this handheld. The stock list leaves out slots 990 to 999, so the EOB I **Autosave** is not offered: save the party in a normal slot first. As in desktop ScummVM, an unreadable `eob.NNN` file in the folder stops the game when the list opens, so copy only real saves into the folder.

EOB's import of original DOS saves (`EOBDATA.SAV`, its "Quick Start Party" prompt) never runs. ScummVM normally asks once per game, but the handheld's launch target is never saved, so the prompt used to return on every start. The backend turns `importOrigSaves` off for every launch.

### Moving saves

The files are ordinary ScummVM saves, so the card can move to another handheld, and the saves can be copied to and from desktop ScummVM v2026.4.0. Desktop ScummVM names saves after the game's target, which is `eob` and `eob2` for the English DOS releases. If the desktop target has another name (for example `eob-1` or `eob-de`), rename the files to match. Copy only `eob*.<digits>`, `eob.fin` and `eob2*.<digits>`; `.bak`, `.new`, `.tmp` and `resume-*` files belong to the handheld. A save copied in from a computer is not the selector's **Continue** target until the next save on the handheld; until then tapping continues the previously recorded save or the Autosave.

## Verification and troubleshooting

Run `test_save_storage.py`, `test_eob_save_sharing.py`, `test_resume_state.py`, `test_eob_autosave_message.py`, `test_eob_autosave_preference.py`, `test_eob_title_exit.py` and `test_battery_status.py` as applicable. On authorized hardware using neutral saves, check missing data, tap/hold, manual saves with periodic saving Off, ordinary autosave, quit/reboot and a missing save record. Look for `boot splash:`, `SD mount:`, `internal saves to card:`, `save folder`, `game scan:`, `selected` and `last-save:` in the boot log. A repeated unusable load is bypassed with a hold; the next committed gameplay save repairs the record. Physically observe restart blanking: software **Exit to DOS** was observed without a flash on Waveshare; this does not establish that hardware reset or power removal is flash-free.
