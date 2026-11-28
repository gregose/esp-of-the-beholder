# Native EOB touch keyboard (issues #9, #59)

An on-screen keyboard for DOS Eye of the Beholder text prompts: character names, the copy-protection word, and save names. It is drawn with EOB's own GUI routines, fonts and palette, so it looks native to the game. The design spec (v2) and mockups are on [#9](https://github.com/gregose/esp-of-the-beholder/issues/9#issuecomment-7136927533).

Status: the engine core, EOB renderer, caller handling and backend text-entry touch mode are implemented and host-tested on top of #7. Greg reported that all on-device keyboard testing passed on 2026-11-24; he did not identify the tested firmware. See [Greg's acceptance](#gregs-acceptance) and the earlier [Device results](#device-results-1b049d8).

#59 (2026-11-28) separates keyboard visibility from the prompt: HIDE collapses the keyboard without ending the prompt, and the EOB1 manual check starts each attempt collapsed. It is host-tested; save-name hide/reopen/cancel passed on the Sunton, and Greg accepted the keyboard and hide behaviour by hand. **The manual check and character naming remain unverified on device** (see [Hide and reopen check](#hide-and-reopen-check-59)).

## Architecture

| Piece | Path (under `third_party/scummvm/`) | Role |
|---|---|---|
| Core | `common/touch_keyboard.{h,cpp}` | Engine-independent layout model, full-pitch hit-testing, commit-on-release with slide, DEL repeat, paging, per-key enable masks, dirty tracking, field-tap caret steps, action queue. No drawing, OSystem or engine types; driven by pointer positions and a millisecond clock. |
| Text-entry signal | `common/text_entry.{h,cpp}` | `TextEntryScope` (RAII, depth-counted) tells an optional backend listener when text entry starts and ends, with the keyboard rect in game coordinates. With no listener it only tracks depth. |
| EOB layout | `engines/kyra/gui/eob_touch_keyboard_layout.h` | The two-page key table (letters, symbols) and the collapsed bar, in 320×200 game pixels. |
| EOB arbitration | `engines/kyra/gui/eob_touch_keyboard_input.h` | Header-only merge of core actions into stock `getTextInput`'s hook contract (a front physical or serial key goes first; queued touch and key input keep arrival order). |
| EOB renderer | `engines/kyra/gui/gui_eob_touchkb.cpp` + hooks in `gui_eob.{h,cpp}` | Draws the panel, echo field and keys with `drawMenuButtonBox`, `gui_drawBox` and `_menuFont`; redirects the field; restores the screen. |
| Callers | `engines/kyra/engine/chargen.cpp`, `engines/kyra/engine/eobcommon.cpp` | Set the prompt context: character naming hides CANCEL; the manual check (`checkPassword()`) starts collapsed. |

The backend listener is in `main/scummvm_backend.cpp`; the physical touch mode
is in `main/touch_gesture.{h,c}` and is fed by `main/board_touch.c`.

Design rules:

- All geometry is in 320×200 game coordinates; no board-specific sizes appear in code. On the Sunton, the 31×28 touch cells are about 10×9 mm (spec §4); other boards scale differently.
- There is no theme framework. Another game reuses the core and writes its own small renderer.
- `OSystem::kFeatureVirtualKeyboard` is not used; the engine draws the keyboard, and the backend must not show one.

### How the renderer hooks `getTextInput`

`GUI_EoB::getTextInput` has three lifecycle hooks:

1. **Entry** (`touchKeyboardBegin`): when the keyboard is wanted, copy the 320×140 area under the panel (y 60–199) and the caller's field background into one heap buffer (44,800 bytes plus at most a few hundred), start a `TextEntryScope`, begin the core for the prompt context, and set the reopen area to the caller's field grown by 8 px. If the context starts open, draw the panel and inset echo field and redirect the field to column 2, y 69; if collapsed, leave the field where the caller put it. Stock code then draws the text, cursor and blink in the echo field, in the caller's font and colours. Screen pages 2, 10 and 12 are not used, because other dialogs own them.
2. **Top of each outer iteration** (`touchKeyboardSetCursor`): mirror `pos`, `len` and the maximum length into the core, so a field tap moves the caret one Left/Right step per iteration from the actual position.
3. **Each inner pass** (`touchKeyboardSyncVisibility`): when the core's hidden state differs from the screen, restore the underlay and the caller's field background, draw the panel when opening, move stock's `x`/`y` to the field now shown, and redraw the field with the current draft, caret and page-2 backup. Stock then keeps editing and blinking there.
4. **Single exit** (`touchKeyboardEnd`): restore the underlay and field background, replay stock's last field draw and page-2 backup at the caller's coordinates, update the screen, and end the scope. This runs on every path, including `shouldQuit()`.

The existing virtual hooks `printClickableCharacters` and `checkClickableCharactersSelection` (FM Towns only in stock; Sega CD overrides them) gain a keyboard path ahead of the FM Towns path:

- Only the front event of `_eventList` is read, because the stock loop removes exactly one event per pass. Mouse motion is polled while a key is held, because motion never reaches `_eventList`.
- Only dirty keys are redrawn, and the screen is updated only when something changed.
- A touch action is emitted only when no KEYDOWN is pending. While the keyboard is active, the loop processes only the front KEYDOWN, and finishes ASCII-0 editing keys immediately. This prevents a key behind a mouse event from being duplicated and prevents a later key from overwriting an edit. The inactive path remains stock.

### Backend touch mode

#7's physical gesture already suits the keyboard in every mode: the first
contact produces immediate left down, move and up at its last reported
position; other contacts are ignored, and after the primary lifts nothing new
starts until every finger is up. There is no right click from the panel.

The `TextEntryScope` callback adds one rule through an atomic mode snapshot
read by the touch task: when text entry begins or ends, a press that is still
held is released with an up at its last position, and contacts are drained
until all fingers lift. A press therefore never crosses into or out of the
keyboard. A generation detects even a begin/end pair between polls.

Serial `0x20 TOUCH` and `0x23 MOUSE` bypass this physical state machine. They
are useful for deterministic keyboard checks but cannot exercise overlapping
contact ownership. Serial `0x21 KEY` and `0x22 TEXT` remain independent.

### Behaviour

- Press highlights the key, sliding moves the highlight, and release commits. Releasing outside the panel cancels the press.
- **DEL** sends Backspace and repeats after 400 ms, then every 100 ms.
- **SPACE** inserts a space; stock ignores a space at position 0.
- **DONE** sends Return. **CANCEL** sends Escape, except for character naming, where CANCEL is hidden because Escape keeps the typed name there.
- **HIDE** collapses the keyboard and sends nothing: the prompt stays open, no attempt is used, and the draft, caret and page are kept. The caller's screen is restored with its own field showing the draft. A bar at y 170 then shows **CANCEL** (where the prompt has it; same Escape) and **KEYBOARD**. Tapping KEYBOARD, or the field (8 px margin), reopens the keyboard. Every other tap is absorbed, so it cannot reach the dialog or game. A reopen needs press and release on the field; the reopening press never types.
- Visibility changes on release, so a press never crosses a change; a press held when visibility changes (for example DEL repeating) is released without committing.
- **123 / ABC** switch pages. Labels are upper case, with no Shift, because DOS EOB forces upper case.
- Tapping the echo field moves the caret toward the tapped character, one step per loop iteration. A newer tap retargets the caret; typing or a physical edit key cancels the move.
- A full field replaces its last character, as in stock.
- Physical and serial `0x21 KEY` / `0x22 TEXT` keys keep working alongside touch, shown or collapsed, with stock Return/Escape meaning.

Bottom row (both pages, y 170): CANCEL x 6–66, HIDE 68–112, SPACE 114–252, DONE 254–314. Collapsed bar: CANCEL x 6–66, KEYBOARD 218–314.

### Prompt contexts

A source audit (2026-11-28) of EOB1 and EOB2 found only three player-facing typed prompts reachable with the keyboard; all go through `GUI_EoB::getTextInput`:

| Prompt | Caller | Start | HIDE | DONE | CANCEL (Escape) |
|---|---|---|---|---|---|
| Character name (EOB1, EOB2) | `chargen.cpp` (`CharacterGenerator::processNameInput`, DOS branch) | open | collapse; name and portrait screen visible | stock Return | hidden: stock Escape keeps the name |
| Manual check (EOB1 only) | `eobcommon.cpp` `checkPassword()`, from the `script_eob.cpp` sequence opcode -1 | **collapsed** each attempt, so the symbol and "find line / enter word" text are readable | collapse; clue visible | stock answer check; a wrong answer starts a new attempt, collapsed again | ends the check, as stock (play continues) |
| Save name (EOB1, EOB2) | `gui_eob.cpp` `runSaveMenu()` slot naming | open | collapse; slot list visible | stock save; an empty name returns to the menu | cancels the slot, as stock |

Not typed input, so unchanged: party transfer (file and slot selection), `runDialogue`, `confirmDialogue2`, `selectCharacterDialogue`, the `EOBDATA.SAV` import question (ScummVM yes/no), and engine hotkeys. The SegaCD and ZH_TWN name paths are gated off. Outside this keyboard: ScummVM's own GUI text fields (the global-menu save description, the launcher) use ScummVM widgets and are reachable only from a physical or serial keyboard (Ctrl+F5); touch cannot open them, so they need separate GUI work if wanted.

### Adding a renderer for another game

Write a layout table (`Common::TouchKeyboard::LayoutDef`) in that game's coordinates. In the game's text-input loop:

- Call `Core::begin()` and `end()` around the prompt, wrapped in a `Common::TextEntryScope`.
- Feed `pointerDown`, `pointerMove` and `pointerUp` with the game's mouse positions, call `update(now)` on every pass, and `setCursor()` after each edit.
- Draw the keys with the game's own button routines, using `pressedKey()`, `takePageDirty()` and `takeKeyDirty()`.
- Map `popAction()` results onto the game's key handling.

Keep engine-specific behaviour out of `common/`.

## Activation

The keyboard is active when **all** of these hold:

- The game is the DOS version, and the language is not ZH_TWN.
- Either `eob_touch_keyboard=true` is set, or the backend reports `kFeatureTouchscreen` (#7) and `eob_touch_controls=true`.

`eob_touch_keyboard=false` forces it off. #7 defaults `eob_touch_controls` to true when the backend reports a touchscreen. The switches are read like `ConfMan.getBool()`: from the game domain, the application domain or a registered default. Missing or malformed values count as unset instead of calling `error()`. On the device, the ScummVM config file is `/scummvm-data/scummvm.ini` on LittleFS. A backend can also call `ConfMan.registerDefault("eob_touch_keyboard", true)`.

If the 44,800-byte underlay can't be allocated, stock text input is used and a warning is logged.

## Development loop

### Host tests (SBX)

The core, the arbitration and a model of the stock DOS input loop are covered by a CxxTest suite, `test/common/touch_keyboard.h`, which runs in ScummVM's own test runner. Build it out of source under the ignored `build/`, inside the worktree's SBX (see [build.md](build.md) §1):

```sh
sbx exec -w "$PWD" "$SBX" bash -lc '
  export PYTHONDONTWRITEBYTECODE=1
  source "$IDF_PATH/export.sh" >/dev/null 2>&1
  mkdir -p build/host-tests && cd build/host-tests
  [ -f config.mk ] || ../../third_party/scummvm/configure --backend=null \
    --disable-all-engines --disable-debug --enable-release-mode
  make -j"$(nproc)" test'
sbx exec -w "$PWD" "$SBX" bash -lc '
  source "$IDF_PATH/export.sh" >/dev/null 2>&1
  python -m unittest tests.test_touch_gesture tests.test_device_frame -v'
```

The environment setting keeps CxxTest's Python bytecode out of the vendored
tree. The runner prints `Running cxxtest tests (N tests)...OK!`. Configure may
print a harmless Git-metadata error because the host worktree metadata is not
mounted in SBX. The suites cover:

- hit regions with no dead pixels, and disabled keys
- commit, slide and cancel
- DEL repeat timing, and paging
- field-tap caret steps behind queued edits and cancellation by touch, physical editing keys or serial text
- queue overflow
- mixed physical, serial and touch input through the input-loop model, including queued mouse events and ASCII-zero edits
- overlapping contact ownership in text entry, press release and drain on mode transitions, and missed begin/end pairs
- serial KEY/TEXT acceptance while text-entry mode is active
- (#59) the layout's HIDE and collapsed keys; per-context initial state and CANCEL enablement; repeated HIDE/reopen through the input-loop model keeping draft, caret and page with no caller exit; KEYBOARD reopen; absorbed collapsed taps, including press/release split across the field; one press per action (the reopening tap does not type, HIDE leaves no repeat, a held press is released on a visibility change); CANCEL sending Escape once shown and collapsed and disabled in both for naming; physical keys, Return and Escape while collapsed; `end()` clearing held and collapsed state

To compile-check the EOB renderer on the host, configure a second directory (for example `build/host-kyra`) with `--enable-engine=kyra,eob` and run `make`. `tools/build.sh` deletes `build/`, so rerun these after a firmware build.

### Firmware build

Commit first, then run `tools/build.sh` as described in [build.md](build.md) §2.
Evidence from 2026-11-24 for revision `7739535f4177d0d11ea45c0759a6ebad17dd8e26`
on #7's first-contact gesture tip `1d15f97fa5a` and the merged #26/#30 base:

- The build succeeded with `scummvm.dirty: false` and an empty dirty-path list. The image SHA-256 is `5584ff010f29e7962ea4cd58093dba54b81ed8d13d6607f8bccd5f161304dd0d` (15,794,176 bytes), and the ScummVM `source_tree_sha256` is `3e9980aacccbc9d662253b5c8b3654c5a8edc0edf01d54d7b752515403035e61`. Image and source hashes were checked against the manifest, and the app bytes match the merged image at `0x10000`.
- The app is `0x441470` bytes (SHA-256 `a6b94e092384b85990350133cdf0a7f350df4618de36d9759c9102f466e780ca`) with 61% of the partition free. It is 35,904 bytes more than the #26 baseline `0x438830`; that increase includes #30, #7 and #9, not the keyboard alone. `idf.py size` reports 174,014 bytes of DIRAM used.
- The keyboard-related objects contain 12 bytes of `.bss` for the signal, 32 bytes of `.data` for the layout's `Rect` initialisers, and 4 bytes of `.bss` for the backend mode. These object sizes are not an isolated whole-image RAM delta.
- While a prompt is open, the 44,800-byte underlay is expected to prefer PSRAM: the backend enables PSRAM-first allocations with `heap_caps_malloc_extmem_enable(0)`. The core state is about 600 bytes of transient heap. Actual allocation locations and runtime heap deltas need device verification; both allocations are freed on exit.

The app, ELF, partition table, merged image and manifest are preserved locally
under `captures/keyboard-candidate-7739535-20261124/`. Earlier candidates,
including the app-only flashed `b3ee13c544d` in
`captures/keyboard-candidate-b3ee13c5-20261124/`, predate #7's gesture change
and are superseded.

### Device verification

Device steps need the board, which one session owns at a time. Discover and
confirm the CH340 port, use app-only flashing so LittleFS saves are kept, and
treat the microSD as read-only. Follow the installed-partition and manifest
checks in [build.md](build.md#app-only-flash-when-preserving-saves) before
using this host command:

```sh
python -m esptool --chip esp32s3 --port "$PORT" --baud 460800 \
  write_flash 0x10000 build/esp_of_the_beholder.bin
```

On 2026-11-24, the installed partition table matched the build, the manifest
matched the clean current source, and the preserved app matched the merged
image at offset `0x10000`. Esptool verified the `b3ee13c` app-only write at
460800 baud. Its erase range was `0x10000`–`0x451fff`, below LittleFS at
`0xb10000`; the merged image was not flashed. Three subsequent reset boots
identified the revision but failed read-only SD initialization with
`ESP_ERR_INVALID_RESPONSE`, `ESP_ERR_NOT_SUPPORTED`, and
`ESP_ERR_INVALID_CRC`. The game did not start, so this is not keyboard or
save-restoration verification. Local logs are under
`captures/keyboard-device-b3ee-20261124/`.

After #7 merged, revision `1b049d809fa9abd1388499a68073b3013fc4bc14`
was built on `main` and app-only flashed at 460800 baud. The installed
partition table matched, the manifest matched the clean source, and esptool
verified the app-only write. The app's SHA-256 is
`a6db90fc4610cc65244471eb3dd54914bcdb39f807d7f9de08a8685a7e345877`;
the erase range again ended at `0x451fff`. Two bounded reset boots reported
`ESP_ERR_INVALID_STATE` and `ESP_ERR_INVALID_ARG` while mounting the SD
read-only, and ScummVM did not start. No saves were written. A USB power cycle
fixed this; see [SD initialization after reset](build.md#troubleshooting). The app, ELF,
manifest, partition read and logs are under
`captures/keyboard-main-1b049d8-20261124/`.

The app-only command bypasses the merged-image flash tool's manifest checks.
Do not flash a merged image when preserving saves: it includes LittleFS.
The `1b049d8` candidate's runtime UART is 230400 baud; flashing baud is separate.

Plan:

1. Verify the default touch controls are enabled, or set `eob_touch_keyboard=true` (see [Activation](#activation)).
2. Start a new party and open character naming. Capture a framebuffer screenshot. Check that the panel, echo field and keys look native and that CANCEL is hidden.
3. Drive input with serial injection:
   - Interleave `text` / `key` with touch and confirm no characters are lost or duplicated, including a field tap followed by typing.
   - `tap` / `drag` for touch, in Sunton screen coordinates. #7 maps the 320×200 game to 768×480 with 16 px side borders; the mapping code is host-tested but this keyboard is **unverified** on the device.
   - Check DEL repeat with `python -m tools.host_device press --port "$PORT" --baud 230400 --hold-ms 1000 717 372` (Sunton panel coordinates).
4. Confirm the native field shows the final name after DONE. Compare the restored screen with the corresponding stock result, allowing for cursor blink phase.
5. Manual check (copy protection): since #59 it starts collapsed; follow [Hide and reopen check](#hide-and-reopen-check-59). If this prompt cannot be reached, mark it unverified.
6. Save menu: open an empty slot, type a name and use CANCEL without saving.
   Do not write any save during this device session. Successful save
   persistence and empty-name handling remain unverified without a separate
   authorization to write a save.
7. Glyph check: on both pages, verify every label is legible in `_menuFont` with at least 2 px margin, and every symbol is legible in the caller's character-name, copy-protection and save-name fonts. Check EOB1 and EOB2 when available; replace or drop bad glyphs and record the result here.
8. Physical feel (needs a person): type a 10-letter name at a normal pace without mistakes, assess the 31×28 cells, and check overlapping contacts produce no extra key or right-click. Keep this separate from framebuffer evidence.
9. Keep a prompt open for at least 10 seconds, check for watchdog warnings, and compare the internal and PSRAM `memory:` logs before and during it. Those totals alone do not prove the underlay's location; use allocation-aware diagnostics to establish placement, and report unverified values if unavailable.

### Hide and reopen check (#59)

The save-naming part passed on the device and Greg accepted the keyboard and hide behaviour by hand (results below); the manual check remains unverified on device. Candidate (2026-11-28, pinned SBX, `BOARD=sunton BUILD_PROFILE=performance`, `CONFIG_LCD_RGB_RESTART_IN_VSYNC` unset): source `307ff1a34d2d025886ce0968068087aa84cd7fb8`, `scummvm.dirty: false`, ScummVM `source_tree_sha256` `a8d8ca87a1d746c28cd50f1c3467b4046f7f3bfc6639f5c52f173f63b38a4e25`; app SHA-256 `a037e894f22efb3b1590f2e9ae3d3c8b95d181202a4cddd483446a1e723e7f62` (4,033,504 bytes), merged image SHA-256 `1c8543c8d7339f33da2e9a8ed85e530cdf5db2342270e3de9acc769486eef80c`. All 439 CxxTest and 117 Python host tests passed; the kyra engine compiled on the host without warnings. Preserved locally under `captures/keyboard-hide-59-307ff1a34d2/`. Flash app-only to keep saves.

1. EOB1, after the level-1 ladder: the manual check appears with no keyboard; the symbol and the full instruction text are readable. Tap the answer field: the keyboard opens with an empty echo field and types nothing.
2. Type part of the answer, HIDE: the dialog returns with the draft in its field. Tap outside the field: nothing happens. Reopen with the field and with KEYBOARD: draft, caret and page intact. Finish and DONE: a correct word continues the game. A wrong word shows a new clue, collapsed again.
3. Collapsed and open CANCEL each end the check as stock Escape does.
4. Character naming and save naming open the keyboard as before; HIDE shows the screen behind with the draft, and reopen works. Character naming shows no CANCEL in either state.
5. Glyph check: HIDE (44 px) and KEYBOARD (96 px) labels fit in `_menuFont` with margins.
6. Serial `KEY`/`TEXT` while collapsed edits the visible field.

#### Device results (`307ff1a`, save naming)

On 2026-11-28 the candidate app was written app-only at `0x10000` on the
Sunton (ESP32-S3 v0.2, 8 MB PSRAM, `/dev/cu.usbserial-2120`). Before the
write, `esptool verify-flash` confirmed that the partition table and the
installed app matched a digest-verified rollback: the 44.1 kHz I2S audio
experiment `5072b6db…ecbb`. The bootloader was entered by esptool's default
reset, as in the audio sweep, with `--after no-reset`; no BOOT press and no
manual DTR toggling. The write verified its hash, and the app booted with the
SD mounted read-only, EOB1 DOS/English detected and `allocation_failures=0`.
The app-only write erased `0x10000`–`0x3e8fff`; there was no separate erase
or merged-image flash. The test steps wrote no save. The serial log
(`boot.raw`) covers only boot, so it does not show whether ScummVM's autosave
(default `autosave_period` 300 s) wrote to LittleFS during or after the check;
that is unverified.

Greg approved the restart at 15:01:49 local time. The keyboard session's
event log recorded the release at 15:01:57. Device pre-verification started
at 15:02:45. A reset discards unsaved in-memory progress; whether any existed
is unknown.
Evidence (`k00`–`k20` frames and PNGs, `pre-verify.txt`,
`candidate-flash.txt`, `boot.raw`) is under
`captures/keyboard-hide-59-307ff1a34d2/`. Input was serial-injected taps,
keys and text only.

Loaded Greg's existing `LVL 2` save, then Camp → Game Options → Save Game,
empty slot:

- The keyboard opened as before. The CANCEL, HIDE, SPACE and DONE labels
  are legible (k08).
- Touch `TEST`, then the 123 page, then HIDE (k09–k10). The save list
  reappeared with `TEST` and the caret in the slot's native field. The bar
  shows CANCEL and KEYBOARD, both legible.
- Collapsed taps on another empty slot, the dialog's own Cancel, and two
  portraits changed nothing (k11).
- Serial `TEXT X` while collapsed appended to the visible field (k12).
  Serial `KEY 8` removed it.
- A tap on the field reopened the keyboard: `TEST`, caret at the end, still
  on the 123 page, and no character typed (k13).
- HIDE, then KEYBOARD, reopened the keyboard with the same state (k14).
- Open CANCEL ended slot entry and returned to the list, as stock Escape
  does (k15). The slot still read `Empty Slot` (k16).
- A second entry, HIDE, then collapsed CANCEL also ended the entry (k17–k18).
- The dialog Cancel and two Exits returned to gameplay (k19–k20).

On 2026-11-28 Greg tested the keyboard and hide modes by hand on this
candidate and reported that they worked well, then accepted #59 for merge.
He did not reach the manual check, and he did not say whether he tried
character naming.

Still unverified on the device (not a merge blocker):

- **Manual check (steps 1–3):** the read-first layout with the clue
  visible, entering an answer end to end, and the new clue after a wrong
  answer. Host tests cover the read-first and hide logic. Greg will check
  this when he reaches the prompt naturally.
- **Character naming:** steps 4 and 5 for that prompt.

The candidate app remains installed. To roll back, check the digest, then
write `5072b6db…` app-only by the same procedure.

### Device results (`1b049d8`)

On 2026-11-24, after a USB power cycle, the installed `1b049d8` app booted
with the SD mounted read-only. Testing used serial-injected touch and keys
only: no flash, reset or save write. Answering **No** to ScummVM's
`EOBDATA.SAV` import prompt writes the `importOrigSaves` config flag, not a
save. Evidence (`s00`–`s17` PNGs and frames, monitor logs) is under
`captures/keyboard-run-1b049d8-20261124/`.

| Check | Result |
|---|---|
| Character naming panel, EOB palette and fonts, CANCEL hidden | Pass (`s08`) |
| Touch `GREG`, serial `TEXT OR`, touch `P`, serial `KEY Y` | No loss or duplication, but **wrong order**: `GORREYGP` (`s09`); fixed in `8065bd0`, see below |
| DEL hold 1000 ms | Repeated, 5 deletions (`s10`) |
| Field tap then touch key | Inserted at the tapped caret: `GAOR` (`s11`) |
| 123/ABC paging, digits and symbols | Legible; typed `GA1-OR` (`s12`, `s13`) |
| DONE | Native name strip shows `GA1-OR`; screen restored (`s14`) |
| Serial-only `TEXT SERIAL` + Enter | Committed `SERIAL` (`s16`, `s17`) |
| Prompt open 25 s | No watchdog warnings |
| Memory | PSRAM free 2,412,124 open vs 2,458,152 closed (46,028 B, ≈ the 44,800 B underlay); internal free 122,431 in both, so the underlay is in PSRAM |

The ordering bug: a KEYDOWN anywhere in the event list deferred touch actions
that had been committed earlier, so later serial keys overtook them. Now only
the front KEYDOWN, which the stock loop consumes in the same pass, defers
touch actions. Host tests cover the reported sequence; the fixed build
`8065bd039e75dfa6be392f2a566742ff9c8c98b2` (merged image SHA-256
`da7c832d8d39d57eedb938b3d87a0067823503c22323739c590a33a4692be705`, app
`daaa22e1b24dee790d912848404668aba51a5b999900bd8d0ed51c22d443a148`) is
preserved under `captures/keyboard-main-8065bd0-20261124/`. It had not been
flashed during this serial-driven run.

`W EspGraphics: updateScreen took ~91 ms` appears on every caret blink. It is
not keyboard-specific: the same warning appears outside text entry, because
`main/esp-graphics.cpp` rebuilds the full frame on each update.

The save-menu test was not run: in game, ScummVM's autosave (default
`autosave_period` 300 s) could write slot 999, which the no-save-write gate
forbids. Run it with `autosave_period=0` or with explicit save-write approval.

Use the shared capture and decoder rather than a separate converter:

```sh
python -m tools.host_device screenshot --port "$PORT" --baud 230400 \
  --output captures/keyboard.frames
sbx exec -w "$PWD" "$SBX" bash -lc \
  'source "$IDF_PATH/export.sh" >/dev/null 2>&1 && python -m tools.decode_screenshot captures/keyboard.frames captures/keyboard.png'
```

Captures contain game screen content and must not be published without
checking it. Do not capture during a timed press: screenshot transfer can delay
input.

## Troubleshooting

- **Keyboard doesn't appear:** check the platform and language gate and the config switch spelling. `eob_touch_keyboard=false` wins over everything. Look for the underlay allocation warning in the log.
- **A typed character lands in the wrong place, or twice:** reproduce it in the input-loop model in `test/common/touch_keyboard.h`. The keyboard-active path processes the front event only; the inactive stock path is unchanged.
- **Garbage under the panel after closing:** the underlay restore uses page 0, with 8-bit DOS pages. Other platforms are gated off.
- **Unexpected right-click or key while typing:** check whether the input was physical or serial. Only serial MOUSE can inject a right click; inspect the `TextEntryScope` callback and physical contact log, and reproduce contact sequences in `tests/test_touch_gesture.py`.

## Greg's acceptance

On 2026-11-24, Greg reported: "All on device testing of the on screen
keyboard has passed, lets get this merged".

Greg did not identify the firmware he tested or provide individual test
results. This records his overall on-device acceptance, not a claim that a
particular build or every previously listed check was independently verified.

Separately, the Project coordinator reported observing Greg's video: the
save-name keyboard showed CANCEL, typed `SAVE 2/3`, and the save completed
with "Game saved." This establishes that observed save-name flow; it does
not establish that CANCEL was exercised. No device access was performed to
record this report.

The earlier serial-run evidence and its limitations remain above. There is
no build-specific hardware result for `8065bd0`, nor a separate detailed
record for CANCEL, copy protection, EOB2 or physical contact checks. Greg's
overall acceptance does not supply those missing details.
