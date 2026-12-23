# ScummVM downstream modifications

This dated record supplements the ScummVM subtree commits and is kept outside
the vendored source so source archives retain the notices. Each entry names
the affected paths and reason; upstream notices and bundled-component terms
remain in `third_party/scummvm`.

## 2026-12-23

- `third_party/scummvm/engines/kyra/gui/saveload_eob.cpp` (#83): with
  `eob_autosave_message`, a failed autosave prints `Autosave failed: check SD
  card` in the player message window. Saves now live on the microSD card with no
  fallback to internal flash, so a missing, full or read-only card must be
  visible during play. The save result and file format are unchanged; the save
  folder, write policy and safe writes are backend code in `main/`.
- Backend-only (#83): `configureSaveSharing` sets `importOrigSaves` false in
  the transient domain, so EOB never imports original DOS saves, and when EOB
  II starts it registers an unsaved `eob` target so the stock
  `TransferPartyWiz` lists EOB I saves from the shared folder. No vendored
  source changes.

## 2026-12-01

- `third_party/scummvm/engines/kyra/engine/eobcommon.{cpp,h}` and
  `third_party/scummvm/engines/kyra/gui/gui_eob.cpp`: let the EOB1/EOB2
  dialogue choice loop receive presses even where a button overlaps the swipe
  pad (#84). These choices do not replace the dungeon's registered arrow
  buttons.

## 2026-11-29

- Backend-only #68/#71 feature separation: `CONFIG_BEHOLDER_GAME_AUTOSAVE`
  registers the periodic-save preference/interval and enables retry, messages
  and the load-menu autosave row. `CONFIG_BEHOLDER_CONTINUE_LAST_SAVE`
  independently attaches gameplay-save recording and selects a last-save slot.
  Neither depends on the other. The existing vendored interval setter,
  `game_autosave` key, save hooks and `resume-*` format remain unchanged;
  this separation makes no further vendor edits. See the separate
  [periodic-saving](boot-ux.md#periodic-game-auto-save) and
  [continuation](boot-ux.md#selector-continuation) guides.

- `third_party/scummvm/base/commandLine.cpp`: on ESP, apply the selected
  `--game` filter to matches in the scanned directory itself as well as child
  directories, so the #71 selector cannot start a different game when several
  are detected in the same folder.
- `third_party/scummvm/engines/kyra/engine/eobcommon.cpp`: on ESP, signal a
  quit when either EOB title menu returns its Exit action; the backend then
  restarts to the #71 selector (the resume record and saves are kept).

## 2026-11-23

- `third_party/scummvm/configure`,
  `third_party/scummvm/backends/platform/esp32/esp32.mk`,
  `third_party/scummvm/backends/platform/esp32/components/scummvm/CMakeLists.txt`,
  `third_party/scummvm/backends/platform/esp32/components/scummvm/idf_component.yml`:
  add the Sunton ESP32-S3/Kyra build configuration, required POSIX filesystem
  and null mixer sources, IDF component metadata, and engine build settings.
- `third_party/scummvm/base/commandLine.cpp`: allow recursive auto-detection
  only on ESP builds and pass the detected game's directory to the engine.
- `third_party/scummvm/engines/kyra/gui/gui_eob.cpp`: stop at the first key
  down event so queued text input preserves character order.
- `third_party/scummvm/backends/platform/esp32/components/scummvm/CMakeLists.txt`:
  keep ScummVM generated configuration, objects, and archives under the project
  build directory rather than modifying the vendored source during builds, and
  create the configured output directory before ESP-IDF validates include paths.

## 2026-11-24

Touch controls v1 (#7). One `scummvm:` commit per feature. Every change is
inactive unless `eob_touch_controls` is on, which by default means the backend
reports `kFeatureTouchscreen`.

- `third_party/scummvm/engines/kyra/engine/eob_touch.h` (new): pure helpers for
  the tap or long-press decision, the enlarged arrow areas and repeat timing,
  shared with the host tests.
- `third_party/scummvm/engines/kyra/gui/gui_eob.cpp`: hands (tap uses,
  long-press picks up), faces and name strips (long-press starts a swap, tap
  on another character completes it), enlarged arrow touch areas and
  hold-to-repeat. The stock swap completion moves into a shared helper.
- `third_party/scummvm/engines/kyra/engine/eobcommon.cpp`,
  `third_party/scummvm/engines/kyra/engine/eobcommon.h`: touch settings, the
  main-loop arrow repeat hook, and a transparent cursor when nothing is held.
- `third_party/scummvm/engines/kyra/graphics/screen_eob.cpp`,
  `third_party/scummvm/engines/kyra/graphics/screen_eob.h`: a 1×1 transparent
  cursor helper.
- `third_party/scummvm/engines/kyra/kyra_v1.h`,
  `third_party/scummvm/engines/kyra/detection.cpp`: a `Touch` debug channel
  for the decision logs.

The import, the first three changes and each touch feature are separate `scummvm:` commits. The
out-of-source build adjustment is a separate integration change. Update this
record whenever a downstream vendor change is added or revised.

## 2026-11-24

Native EOB touch keyboard (#9); see `docs/touch-keyboard.md`.

- `third_party/scummvm/common/touch_keyboard.{h,cpp}`,
  `third_party/scummvm/common/text_entry.{h,cpp}`,
  `third_party/scummvm/common/module.mk`: add an engine-independent touch
  keyboard core and a `TextEntryScope` begin/end signal for backends.
- `third_party/scummvm/engines/kyra/gui/eob_touch_keyboard_layout.h`,
  `third_party/scummvm/engines/kyra/gui/eob_touch_keyboard_input.h`,
  `third_party/scummvm/test/common/touch_keyboard.h`: add the EOB key layout,
  hook input arbitration and CxxTest host tests.
- `third_party/scummvm/engines/kyra/gui/gui_eob_touchkb.cpp`,
  `third_party/scummvm/engines/kyra/gui/gui_eob.{h,cpp}`,
  `third_party/scummvm/engines/kyra/module.mk`: draw the keyboard with EOB's
  own GUI during DOS `getTextInput()`, redirecting the field into the panel
  and restoring the screen on exit; gated by `eob_touch_keyboard` or
  touchscreen plus `eob_touch_controls`.
- `third_party/scummvm/engines/kyra/engine/chargen.cpp`: mark the character
  name prompt so the keyboard hides CANCEL there.
- `third_party/scummvm/engines/kyra/gui/eob_touch_keyboard_input.h`,
  `third_party/scummvm/engines/kyra/gui/gui_eob.cpp`,
  `third_party/scummvm/test/common/touch_keyboard.h`: while the keyboard is
  active, consume key events in queue order and finish ASCII-zero editing keys
  before later keys. This avoids duplicate or lost serial/physical input
  alongside touch; the inactive path is unchanged.
- `third_party/scummvm/engines/kyra/gui/eob_touch_keyboard_input.h`,
  `third_party/scummvm/engines/kyra/gui/gui_eob_touchkb.cpp`,
  `third_party/scummvm/test/common/touch_keyboard.h`: cancel a pending
  field-tap caret movement when physical or serial input types a character,
  so the stale tap cannot move the caret after the new input.
- `third_party/scummvm/common/touch_keyboard.cpp`,
  `third_party/scummvm/test/common/touch_keyboard.h`: retain a field-tap
  target while earlier edits are queued, even if the current cursor is
  already at that target.
- `third_party/scummvm/engines/kyra/gui/eob_touch_keyboard_input.h`,
  `third_party/scummvm/engines/kyra/gui/gui_eob_touchkb.cpp`,
  `third_party/scummvm/test/common/touch_keyboard.h`: defer a committed
  touch key only for the KEYDOWN at the front of the event list, not for any
  queued KEYDOWN, so touch and serial/physical characters keep arrival order.

Each group is a separate `scummvm:` commit.

## 2026-11-28

- `third_party/scummvm/engines/engine.{h,cpp}` (#68): add an explicit autosave
  interval setter that restarts the timer and accepts zero to disable it.
  Existing engine behavior is unchanged until a caller uses this setter.
- `third_party/scummvm/engines/kyra/engine/eobcommon.{h,cpp}`,
  `third_party/scummvm/engines/kyra/gui/gui_eob.cpp`,
  `third_party/scummvm/engines/kyra/resource/staticres_eob.cpp` (#68):
  add a native DOS EOB `Game auto save` On/Off Preferences row only when the
  backend registers the application-wide `game_autosave` setting. The setter
  persists it, immediately stops/restarts the autosave timer and calls
  `applyBackendSettings` (device volume only since #71 v3); manual saving/loading
  remain unchanged. Optional volume and native keyboard/touch navigation
  are preserved.
  Since #71 v3 (2026-11-29) the setting only controls periodic autosaving:
  the backend's `applyBackendSettings` no longer drops the last-save record,
  which tracks every gameplay save, and selector loading never reads the
  setting. The only vendor change is comment wording in `eobcommon.cpp` and
  `staticres_eob.cpp` (no longer "autosave/resume").
- `third_party/scummvm/engines/kyra/engine/eobcommon.{h,cpp}`,
  `third_party/scummvm/engines/kyra/gui/saveload_eob.cpp` (#68):
  opt-in `eob_autosave_message` prints `Game autosaved` in EOB's existing
  player message window after a successful autosave. The save result and
  manual-save paths remain unchanged; failed and deferred autosaves do not
  print success. The original #68 backend enabled it with the combined
  resume-on-boot switch; since 2026-11-29 it is enabled solely by
  `CONFIG_BEHOLDER_GAME_AUTOSAVE`, independently of selector continuation.
- `third_party/scummvm/backends/platform/esp32/components/scummvm/CMakeLists.txt`
  (#40): pass the IDF-selected optimization level and disabled-assertion
  `NDEBUG` flag to both external C and C++ compilation. Disable ScummVM
  configure's independent optimization selection so it cannot override IDF.
  Debug remains assertion-enabled and now explicitly uses `-Og` for the
  external archives, rather than leaving their optimization unspecified.
  Pass the pinned C compiler and C flags to `make` as well: configure
  persists C++ flags in `config.mk`, but does not persist `CFLAGS`.
- `third_party/scummvm/engines/kyra/gui/gui_eob.cpp`,
  `third_party/scummvm/engines/kyra/engine/eob_touch.h` (#34): in touch mode,
  a tap on the memorize/pray spell list acts on the tapped spell. Stock code
  applies the click to the highlighted row, which follows the pointer only on
  the frame after a hover; a tap warps and clicks in one frame, so it counted
  the previously tapped spell. Taps off a listed spell do nothing. Touch mode
  off, keyboard controls and SegaCD are unchanged.
- `third_party/scummvm/engines/kyra/graphics/eob_anim_pacing.h` (new),
  `third_party/scummvm/engines/kyra/graphics/screen_eob.cpp` (#35): after an
  `updateScreen()` slower than one 60 Hz frame, schedule the next frame of
  `drawExplosion` (Magic Missile and other impact explosions) and
  `drawVortex` (Cone of Cold) one frame after the update ended. Upstream
  makes that frame due immediately; once a full Sunton present spans two
  panel refreshes, every particle step presents and a 0.5 s explosion takes
  minutes. Fast updates keep the upstream schedule; particle motion, colors
  and the game state are unchanged.
- `third_party/scummvm/engines/kyra/gui/gui_eob.cpp` (#52): in touch mode,
  `confirmDialogue2` (EOB1 save-overwrite, EOB2 character generation and
  Darkmoon Yes/No prompts) hit-tests a click at the pointer position read
  after `checkInput()`. Stock code reads the pointer before polling the
  frame's events, so a tap, which warps and clicks in one frame, was ignored
  or registered the button pointed at before. Touch mode off, keyboard
  controls and the button-style `confirmDialogue` are unchanged.
- `third_party/scummvm/engines/kyra/gui/gui_eob.cpp` (#61, 2026-11-28): in
  touch mode, `simpleMenu_process` (EOB1 character creation and title menu,
  EOB2 main and utility menus) follows the pointer only on a fresh press.
  Stock code hit-tests the pointer on every idle frame, and a touchscreen
  leaves it where the last tap lifted, so the next menu highlighted the row
  under the previous screen's tap. Touch mode off (mouse hover), keyboard
  focus and navigation, and press selection are unchanged.
- `third_party/scummvm/engines/kyra/gui/gui_eob.{h,cpp}`,
  `third_party/scummvm/engines/kyra/engine/eob_touch.h` (#53): in touch mode
  (not SegaCD), the save/load slot dialog draws up/down page buttons in its
  bottom bar between the slot counter and Cancel. Stock code reaches its 990
  slots only with keys or the mouse wheel, which a touchscreen cannot send.
  A press is fed to the stock PageUp/PageDown branch (step
  `_numSlotsVisible`, stock clamping and counter); holding repeats with the
  touch repeat timings. Row taps, Cancel, keys, the wheel, SegaCD and touch
  mode off are unchanged.
- `third_party/scummvm/common/touch_keyboard.{h,cpp}` (#59): add a hidden
  (collapsed) state to the touch keyboard core. HIDE and SHOW actions change
  visibility without queueing anything for the caller. While hidden, only
  the layout's collapsed keys and a caller-set reopen area accept presses;
  every other press is captured and dropped. A reopen needs both press and
  release inside the area. A press held across a visibility change is
  released without committing.
- `third_party/scummvm/engines/kyra/gui/eob_touch_keyboard_{layout,input}.h`,
  `third_party/scummvm/engines/kyra/gui/gui_eob_touchkb.cpp`,
  `third_party/scummvm/engines/kyra/gui/gui_eob.{h,cpp}`,
  `third_party/scummvm/engines/kyra/engine/{chargen,eobcommon}.cpp` (#59):
  add a HIDE key and a collapsed bar (CANCEL, KEYBOARD) to the EOB keyboard.
  HIDE restores the caller's screen and stock field with the current draft
  and caret, without leaving `getTextInput()`. Tapping the field or KEYBOARD
  reopens it on the same page. The EOB1 manual check (`checkPassword()`)
  now sets a context that starts each attempt collapsed, so its clue is
  readable first. CANCEL still sends Escape with stock results, and is still
  hidden for character naming. Return/Escape semantics, other callers and
  the keyboard-off path are unchanged.
- `third_party/scummvm/test/common/touch_keyboard.h` (#59): host tests for
  hide/reopen, absorbed taps, one press per action, per-context initial
  state and collapsed CANCEL/keys.
- `third_party/scummvm/backends/platform/esp32/components/scummvm/CMakeLists.txt`
  (#18): derive the external configure `--host` alias from the IDF-selected
  C compiler (architecture flags already arrive via `CMAKE_C_FLAGS`) (`xtensa-esp32s3-elf` for Sunton,
  `riscv32-esp-elf` for the Waveshare ESP32-P4-WIFI6-Touch-LCD-5) instead of
  hardcoding `xtensa-esp32s3-elf`, so the ScummVM library is built for the
  selected chip.

## 2026-11-28

Speaker volume in EOB Camp → Preferences (#64); see "Waveshare P4 audio" in
`docs/build.md`.

- `third_party/scummvm/engines/kyra/resource/staticres_eob.cpp`: add a DOS
  options-menu layout with a volume row under "Sounds", in the same way as the
  FM-Towns and PC-98 layouts. It is selected only when the backend registers
  the `device_volume_levels` default.
- `third_party/scummvm/engines/kyra/gui/gui_eob.cpp`: label the row
  "Volume: N of M". A tap cycles `device_volume` in the application domain and
  calls `OSystem::applyBackendSettings()`. "Bar Graphs" moves to the next row.
- `third_party/scummvm/engines/kyra/engine/eobcommon.{h,cpp}`: add the
  `_prefMenuDeviceVolume` layout flag.

The original Waveshare autosave/resume work (#68), now described in the
separate periodic-saving, selector-continuation and quit-to-title sections
in `docs/build.md`. Every change is inactive unless the ESP
backend sets its transient key.

- `third_party/scummvm/engines/kyra/engine/eob.cpp`,
  `third_party/scummvm/engines/kyra/engine/darkmoon.cpp`,
  `third_party/scummvm/engines/kyra/engine/eobcommon.cpp`: `eob_skip_intro`
  starts at the main menu instead of the intro after a quit-to-title restart.
  Since #71 v3 (2026-11-29) the backend sets it only when a tap in the game
  selector finds the recorded last save missing, unreadable or for another
  target, so the player lands on the title instead of a loop or the intro.
- `third_party/scummvm/engines/kyra/gui/gui_eob.{h,cpp}`,
  `third_party/scummvm/engines/kyra/engine/eobcommon.{h,cpp}`:
  `eob_load_menu_autosave` lists a readable autosave (slot 999) as the first
  Load-menu row; manual slot ids, the Save menu and paging are otherwise
  unchanged.
- `third_party/scummvm/engines/engine.cpp`: `autosave_retry_when_allowed`
  keeps a due autosave pending while the engine disallows saving, instead of
  postponing it by 5 minutes.
- `third_party/scummvm/engines/kyra/engine/eobcommon.{h,cpp}`,
  `third_party/scummvm/engines/kyra/gui/gui_eob.cpp`,
  `third_party/scummvm/engines/kyra/engine/{eob,darkmoon}.h`:
  `eob_quit_to_title` makes Camp → Quit Game → Yes end the main loop and
  return to the title menu in-process instead of quitting the engine (which
  the ESP backend turns into a device restart). New Party and Transfer after
  a return reset the party and level state; the engine sets the transient
  `eob_returned_to_title` for the backend. SegaCD keeps quitting.

Open the EOB automap from the compass, with touch controls on the map (#70);
see "Compass map" in `docs/touch-controls.md`. Touch mode only; with touch mode
off the automap is unchanged.

- `third_party/scummvm/engines/kyra/gui/gui_eob.cpp`: in touch mode (not
  SegaCD, spellbook closed) give the live automap button (index 99, stock
  0x0) the compass-plate rectangle and left-release flags. `_buttonDefs`
  stay stock.
- `third_party/scummvm/engines/kyra/gui/automap_eob.{h,cpp}`: in touch mode
  lay out a stone button column left of the map with Up, Down and Back
  buttons in the map's palette; translate completed taps into the existing
  Down/Up/Escape key branches; draw floor buttons with no visited floor that
  way as a flat, sunken slot with carved (stone, not gold) arrow and label
  (changed 2026-11-28: the first dimmed-gold look was not noticed on the
  device); return the game pointer to the compass on exit. English-only labels.
  Because `GUI_EoB::processButtonList` returns 0 for a button release when
  there is no button list, the map loop detects the lift of a pressed touch
  button from `EventManager::getButtonState()` (fixed 2026-11-28 after Back
  did not close the map on the Waveshare). Fixed 2026-11-29 (#75): the side
  panel's x position did not include the button column, so on the Waveshare
  the legend covered the right 142 px of the map; it now starts after the map.
- `third_party/scummvm/engines/kyra/engine/eob_touch.h`: pure helpers for the
  compass area, button geometry, hit tests, floor stepping and tap
  resolution, used by the host tests.

Optional swipe pad in place of the EOB movement arrows (#33, 2026-11-28); see
[Swipe pad movement option](touch-controls.md#swipe-pad-movement-option).
Touch mode only, low-res EOB (not SegaCD); default and touch mode off are unchanged.

- `third_party/scummvm/engines/kyra/kyra_v1.h`, `engine/kyra_v1.cpp`: a
  virtual `interceptPointerEvent` hook (default: no) called by `updateInput`
  before an event is queued, so EOB can own a whole pad stroke and no poll
  loop can split a quick flick; a `beforeInputPoll` hook (2026-11-29) also
  lets EOB invalidate pending gestures when a nested loop starts polling.
- `third_party/scummvm/engines/kyra/gui/gui_eob.cpp`: the pad (owned area and
  live gates, setup from the PLAYFLD arrow art in `gui_drawPlayField`, idle and
  flash drawing, stroke capture, one-command dispatch through the stock arrow
  callbacks, lost-release handling, dropping strokes polled by nested loops,
  i.e. with `_isSaveAllowed` clear, and draining events accumulated during a
  non-polling callback as nested input (2026-11-29)), a redraw after the camp menu, and the
  Preferences "Movement: Arrows / Swipe pad" row (cases 0x8011/0x8012,
  `updateOptionsStrings`, `getMenuString`).
- `third_party/scummvm/engines/kyra/resource/staticres_eob.cpp`: one extra
  Preferences button def per layout, appended after Done so stock indices are
  unchanged, enabled with `_prefMenuMovePad`.
- `third_party/scummvm/engines/kyra/engine/eobcommon.{h,cpp}`: pad and stroke
  state, the `eob_touch_move_pad` (application domain, saved),
  `eob_touch_swipe_distance` (20), `eob_touch_swipe_max_ms` (1000) and
  `eob_touch_pad_flash_ms` (250) settings, and the call from `runLoop` before
  `checkInput()`.
- `third_party/scummvm/engines/kyra/engine/eob_touch.h`: pure helpers for the
  pad area, stroke classification, direction-to-arrow mapping, arrow-art
  measurement and pad rendering, used by the host tests.
