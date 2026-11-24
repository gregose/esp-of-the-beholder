# Native EOB touch keyboard (issue #9)

An on-screen keyboard for DOS Eye of the Beholder text prompts: character names, the copy-protection word, and save names. It is drawn with EOB's own GUI routines, fonts and palette, so it looks native to the game. The design spec (v2) and mockups are on [#9](https://github.com/gregose/esp-of-the-beholder/issues/9#issuecomment-7136927533).

Status: the engine core, the EOB renderer and the caller handling are implemented and host-tested. The backend text-entry touch mode (spec §2.3) is **not implemented**; it builds on the touch-controls gesture code from #7. Nothing in this document has been verified on a device yet; see [Unverified](#unverified).

## Architecture

| Piece | Path (under `third_party/scummvm/`) | Role |
|---|---|---|
| Core | `common/touch_keyboard.{h,cpp}` | Engine-independent layout model, full-pitch hit-testing, commit-on-release with slide, DEL repeat, paging, per-key enable masks, dirty tracking, field-tap caret steps, action queue. No drawing, OSystem or engine types; driven by pointer positions and a millisecond clock. |
| Text-entry signal | `common/text_entry.{h,cpp}` | `TextEntryScope` (RAII, depth-counted) tells an optional backend listener when text entry starts and ends, with the keyboard rect in game coordinates. With no listener it only tracks depth. |
| EOB layout | `engines/kyra/gui/eob_touch_keyboard_layout.h` | The two-page key table (letters, symbols) in 320×200 game pixels. |
| EOB arbitration | `engines/kyra/gui/eob_touch_keyboard_input.h` | Header-only merge of core actions into stock `getTextInput`'s hook contract (physical keys keep priority). |
| EOB renderer | `engines/kyra/gui/gui_eob_touchkb.cpp` + hooks in `gui_eob.{h,cpp}` | Draws the panel, echo field and keys with `drawMenuButtonBox`, `gui_drawBox` and `_menuFont`; redirects the field; restores the screen. |
| Callers | `engines/kyra/engine/chargen.cpp` | Sets the character-name context, which hides CANCEL. |

Design rules:

- All geometry is in 320×200 game coordinates; no board-specific sizes appear in code. On the Sunton, the 31×28 touch cells are about 10×9 mm (spec §4); other boards scale differently.
- There is no theme framework. Another game reuses the core and writes its own small renderer.
- `OSystem::kFeatureVirtualKeyboard` is not used; the engine draws the keyboard, and the backend must not show one.

### How the renderer hooks `getTextInput`

`GUI_EoB::getTextInput` stays stock except for three one-line hooks:

1. **Entry** (`touchKeyboardBegin`): when the keyboard is wanted, copy the 320×140 area under the panel (y 60–199) into a 44,800-byte heap buffer, start a `TextEntryScope`, draw the panel and inset echo field, begin the core, and redirect the field to column 2, y 69. Stock code then draws the text, cursor and blink in the echo field, in the caller's font and colours. Screen pages 2, 10 and 12 are not used, because other dialogs own them.
2. **Top of each outer iteration** (`touchKeyboardSetCursor`): mirror `pos`, `len` and the maximum length into the core, so a field tap moves the caret one Left/Right step per iteration from the actual position.
3. **Single exit** (`touchKeyboardEnd`): restore the underlay, replay stock's last field draw and page-2 backup at the caller's coordinates, update the screen, and end the scope. This runs on every path, including `shouldQuit()`.

The existing virtual hooks `printClickableCharacters` and `checkClickableCharactersSelection` (FM Towns only in stock; Sega CD overrides them) gain a keyboard path ahead of the FM Towns path:

- Only the front event of `_eventList` is read, because the stock loop removes exactly one event per pass. Mouse motion is polled while a key is held, because motion never reaches `_eventList`.
- Only dirty keys are redrawn, and the screen is updated only when something changed.
- A touch action is emitted only when no KEYDOWN is pending. An ASCII-0 editing key (Backspace, Left, Right) left by the previous scan is finished first.

### Behaviour

- Press highlights the key, sliding moves the highlight, and release commits. Releasing outside the panel cancels the press.
- **DEL** sends Backspace and repeats after 400 ms, then every 100 ms.
- **SPACE** inserts a space; stock ignores a space at position 0.
- **DONE** sends Return. **CANCEL** sends Escape, except for character naming, where CANCEL is hidden because Escape keeps the typed name there.
- **123 / ABC** switch pages. Labels are upper case, with no Shift, because DOS EOB forces upper case.
- Tapping the echo field moves the caret toward the tapped character, one step per loop iteration. A newer tap retargets the caret; typing or a physical edit key cancels the move.
- A full field replaces its last character, as in stock.
- Physical and serial `0x21 KEY` / `0x22 TEXT` keys keep working alongside touch.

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

`eob_touch_keyboard=false` forces it off. The switches are read like `ConfMan.getBool()`: from the game domain, the application domain or a backend-registered default. Missing or malformed values count as unset instead of calling `error()`. On the device, the ScummVM config file is `/scummvm-data/scummvm.ini` on LittleFS. A backend can also call `ConfMan.registerDefault("eob_touch_keyboard", true)`.

If the 44,800-byte underlay can't be allocated, stock text input is used and a warning is logged.

## Development loop

### Host tests (SBX)

The core, the arbitration and a model of the stock DOS input loop are covered by a CxxTest suite, `test/common/touch_keyboard.h`, which runs in ScummVM's own test runner. Build it out of source under the ignored `build/`, inside the worktree's SBX (see [build.md](build.md) §1):

```sh
sbx exec -w "$PWD" "$SBX" bash -lc '
  source "$IDF_PATH/export.sh" >/dev/null 2>&1
  mkdir -p build/host-tests && cd build/host-tests
  [ -f config.mk ] || ../../third_party/scummvm/configure --backend=null \
    --disable-all-engines --disable-debug --enable-release-mode
  make -j"$(nproc)" test'
```

The runner prints `Running cxxtest tests (N tests)...OK!`. The suite covers:

- hit regions with no dead pixels, and disabled keys
- commit, slide and cancel
- DEL repeat timing, and paging
- field-tap caret steps and their cancellation
- queue overflow
- mixed physical and touch input through the stock-loop model, including a physical Left, Right or Backspace followed by a touch character

To compile-check the EOB renderer on the host, configure a second directory (for example `build/host-kyra`) with `--enable-engine=kyra,eob` and run `make`. `tools/build.sh` deletes `build/`, so rerun these after a firmware build.

### Firmware build

Commit first, then run `tools/build.sh` as described in [build.md](build.md) §2. Evidence from 2026-11-24 (revision `d70a3f83733`, the last code commit before the docs commit):

- The build succeeded with `scummvm.dirty: false` and an empty dirty-path list. The image SHA-256 is `53cf63c6d518bba07ff9d23aba2ad961a65b7277a1395eec6421824a1971e5e1` (15,794,176 bytes), and the ScummVM `source_tree_sha256` is `fb4273c3003552bcd1fcc6562533d45927dac92179aedd91409b46f6c46c99db`.
- The app is `0x439ef0` bytes, 5,824 bytes more than the #26 baseline `0x438830`. 62% of the app partition is free.
- The new code adds 44 bytes of static RAM: 12 bytes of `.bss` for the signal and 32 bytes of `.data` for the layout's `Rect` initialisers. The key tables are in flash.
- While a prompt is open, the 44,800-byte underlay is above `CONFIG_SPIRAM_MALLOC_ALWAYSINTERNAL` (16,384), so it is allocated in PSRAM. About 600 bytes of core state are allocated from internal heap. Both are freed when the prompt closes.

### Device verification (pending)

Device steps need the board, which one session owns at a time. Use app-only flashing so the LittleFS saves are kept, and treat the microSD as read-only. Plan:

1. Enable `eob_touch_keyboard=true` (see [Activation](#activation)).
2. Start a new party and open character naming. Capture a framebuffer screenshot. Check that the panel, echo field and keys look native and that CANCEL is hidden.
3. Drive input with serial injection:
   - `text` / `key` for physical-key coexistence.
   - `tap` / `drag` for touch, in Sunton screen coordinates. Converting a game point to screen coordinates depends on #7's mapping (about 2.4× with side borders) and is **unverified**.
   - Check DEL repeat with a long press: `drag` with no movement, or separate down/up injections.
4. Confirm the native field shows the final name after DONE, and that the screen under the panel is restored.
5. Copy protection: confirm the item picture (around game x 116, y 29) is fully visible above the panel. CANCEL should behave like stock Escape.
6. Save menu: name a lower slot, cancel, and enter an empty name to check that the keyboard reappears cleanly.
7. Glyph check: page through the symbols and confirm every label renders well in `_menuFont` for EOB1 (and EOB2 when available). Replace or drop bad glyphs in the layout table and record the result here.
8. Physical feel (needs a person): typing speed, mis-hits, and whether the 31×28 cells are large enough. Keep this separate from framebuffer evidence.

## Troubleshooting

- **Keyboard doesn't appear:** check the platform and language gate and the config switch spelling. `eob_touch_keyboard=false` wins over everything. Look for the underlay allocation warning in the log.
- **A typed character lands in the wrong place, or twice:** reproduce it in the stock-loop model in `test/common/touch_keyboard.h` before changing the hooks. Stock has a known quirk where a KEYDOWN behind a mouse event can be scanned twice; only fix it if it is observed, as a separate downstream change.
- **Garbage under the panel after closing:** the underlay restore uses page 0, with 8-bit DOS pages. Other platforms are gated off.
- **Right-click or holds fire while typing:** the backend text-entry mode (§2.3) is not implemented yet.

## Unverified

- Everything on the device: the rendering, the glyph check, the item-picture visibility in copy protection, touch feel, and serial-injected touch coordinates.
- Backend §2.3: suspending chords and holds during text entry, the primary-contact ownership rule and its overlap test, and keeping serial KEY/TEXT working. Pending #7's `main/touch_gesture.c`.
- EOB2: the layout is shared, but has only been reasoned about, not run.
