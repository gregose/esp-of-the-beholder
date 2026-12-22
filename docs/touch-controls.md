# EOB Touch Controls v1: Spec

The first set of touch-control improvements for Eye of the Beholder 1 and 2 (DOS) in ESP of the Beholder. This is the implementation spec for issue #7. It replaces the earlier right-click design options in that issue.

**Scope**
1. Character hands and portraits: tap a hand to use or attack, long-press it to pick the item up.
2. Hold to repeat on the game's own movement arrows.
3. Larger, invisible touch areas around those arrows.
4. Hide the normal mouse pointer, keep the held-item cursor, and fix the held-item colours (§5).

**Ground rules from Greg**
- **No new on-screen UI.** Reuse the game's own elements; nothing is drawn that the game doesn't already draw.
- Escape-only actions are already covered by on-screen buttons or taps (checked separately), so none of that is in scope here.
- Source references are to ScummVM **v2026.4.0** (pinned commit `7d2709da5136866589f7602f5f5a7b17de03420e`), `engines/kyra/`.

> **Coordinator review (2026-11-23).** Greg's spec, checked against the repository. Changes from the original draft:
> - **Engine changes are commits in the vendored ScummVM subtree** (#26), made under the AGENTS.md rules. This replaces the old static-patch workflow (D-015). Touch work starts after #26 merges.
> - **The backend does not yet report `kFeatureTouchscreen`**, which the touch-mode default depends on. Adding it is in scope.
> - **The yellow cursor is a deliberate backend override**: `drawCursorInto` in `main/esp-graphics.cpp` paints every opaque cursor pixel bright yellow. It is a confirmed bug to fix; Greg checked that stock desktop ScummVM doesn't do this (§5.3).
> - **Sunton scaling is 2.4×, not 2×.** 320×200 maps to 768×480, centred with 16-pixel black borders left and right. Sizes in §4.2 are recalculated.
> - **Touches in the left and right borders are currently dropped.** The left border sits right next to the arrows, so it should count as the game's edge column (§4.3).
> - **Reuse the paused #7 work-in-progress**: the `0x23 MOUSE` serial opcode and the gesture state machine (§1). *Revised 2026-11-24:* the two-finger right click was later removed (§1).
> - **Device tests are automated and log-based**, with timed presses. They must not depend on Greg watching the panel (§7).
> - **EOB2 runs only on desktop for now.** Device support for EOB2 is #12, so EOB2 checks here are desktop-only.
> - **Right-click audit (pinned source).**
>   - Only the hands and the name strips do something different on a right click. Every other button, menu and dialogue treats a right click like a left one. The save/load slots and the character-generation portrait picker accept only the left button.
>   - So long-press is limited to the hands, the faces and the name strips. Adding it anywhere else would only delay the tap.
  - Re-checked 2026-11-24: in touch mode every right-click action has a single-finger equivalent (tap a hand to use, long-press a hand to pick up, long-press a name strip or face to start a swap, tap another character to complete it). The two-finger right-click fallback was therefore unnecessary and Greg had it removed.
>   - Every EOB button fires on the **press**, so long-press needs the action held back until the finger lifts or the threshold passes (§2.1).
> - **`mousebtswap` affects only the hands**, contrary to the first draft of this review. It still isn't used, because a tap can't be told from a long-press at the moment of the press.
> - **Party swap:**
>   - Long-press also works on the face, because the name strip is only about 2.6 mm tall.
>   - Tapping another character completes the swap. Stock swap mode cancels on any left click.

## Implementation status (v1, 2026-11-24)

Implemented on the #7 branch, rebased onto main after the #26 subtree migration
merged.
Every engine change is a separate `scummvm:` commit in `third_party/scummvm`.
Backend, tooling and tests are separate commits. The table maps each section to
where it lives:

| Spec | Where |
|---|---|
| §1 backend: `kFeatureTouchscreen`, single-finger gestures, `0x23 MOUSE` | `main/esp-graphics.cpp`, `main/touch_gesture.c`, `main/board_touch.c`, `main/protocol_endpoint.c` |
| §2 hands, faces, name strips, swap completion | `engines/kyra/gui/gui_eob.cpp` (`touch_handleCharBoxPress`, `touch_completeCharacterSwap`, shared `gui_completeCharacterSwap`) |
| §3 hold to repeat | `touch_updateArrowHold`, called from `EoBCoreEngine::runLoop` |
| §4 arrow areas | `EoBCoreEngine::gui_initButton` and the table in `engines/kyra/engine/eob_touch.h` |
| §4.3 border clamping | `main/panel_map.c` |
| §5.2 hidden pointer | `Screen_EoB::setTransparentMouseCursor`, used in `go()` and `setHandItem(0)` |
| §5.3 cursor colours | `EspGraphicsManager::drawCursorInto` |
| §6 settings | `EoBCoreEngine::registerDefaultSettings` / `readSettings` |

**Choices and deviations**
- **Polling, not a state machine** (§2.2). A left press on a hand, face or name strip polls `updateInput()` every 5 ms until it is released or reaches the long-press time. That blocks the game loop for at most `eob_touch_longpress_ms`, and only for those targets. Queued events are read but not removed. The decision itself is `EoBTouch::classifyPress` in `eob_touch.h`.
- **Hand with an item on the cursor:** the press places or swaps the item immediately (stock left click), with no wait.
- **Name-strip tap** only selects, as a stock left click does. **Face tap** opens the inventory on release.
- **Arrow areas** are set on the live `Button` in `gui_initButton`, not by patching `_buttonDefs`. The engine draws no arrow highlight from these rectangles (`data0Val1` is 0), so a separate hit rectangle is not needed. This keeps `_buttonDefs` stock and follows a change to `eob_touch_controls` when the button lists are rebuilt.
  - The areas tile x 0–67, y 121–175, inclusive, exactly as in §4.1.
  - The static button table was checked, with the EOB1 spellbook and Chinese EOB2 adjustments applied: in every button list that includes the arrows (lists 1–6), no other button reaches x 0–67, y 121–175. The nearest are the EOB1 spellbook tabs from x 71. Inventory slot positions are loaded from `kyra.dat` at runtime; a left-border arrow press also turned the party on the EOB1 inventory screen. SegaCD has a different layout and is excluded.
- **Repeat** starts when `checkInput` reports an arrow button for a left mouse press (`_gui->_progress == 0`, `_flagsMouseLeft == 1`); keyboard presses never start it. It stops when:
  - the finger is released or leaves the arrow's area;
  - the arrow drops out of the active button list (camp menu, dialogue, swap mode and other modal lists);
  - the spellbook is open (`_updateFlags`);
  - a step leaves the party on the same block.
  - A repeat fires only after the previous move has been drawn (`!_sceneUpdateRequired`), so nothing queues.
  - A press made into a wall bumps once more at the first repeat, then stops.
- **Hidden pointer:** a 1×1 cursor whose only pixel is the key colour. The backend stores nothing for a fully transparent cursor.
- **No two-finger right click** (Greg, 2026-11-24). The right-click audit found no touch-mode action that needs it, so the chord recogniser and its `TOUCH_CHORD_MS` wait are gone. The first finger sends left down on contact, with no wait. It is authoritative: extra contacts are ignored, and after it lifts nothing new starts until every finger is up. Right click remains available from a real mouse on desktop and from `0x23 MOUSE` injection.
- **Hardware-agnostic:** engine touch logic uses 320×200 game pixels. The backend derives scale, letterbox and clamping from the panel and game sizes (`panel_fit_rect`, `panel_map_point`). The 2.4× and millimetre figures in §4.2 describe the Sunton only.
- **Text entry:** #9 keeps this gesture and adds a release-and-drain on
  text-entry begin/end in `touch_gesture.c`; see [touch-keyboard.md](touch-keyboard.md#backend-touch-mode).
  Device verification of that mode is pending.

**Debug output.** The engine's `Touch` debug channel (`--debugflags=Touch`, on by default in the device argv) logs one line per decision:
- `eob-touch: hand char=N slot=top|bottom tap -> use`, `long-press -> pickup`, `held -> place`, `cancel -> none`
- `eob-touch: face|name char=N long-press -> swap-start`, `face char=N tap -> inventory`, `name char=N tap -> select`
- `eob-touch: swap from=N to=M -> complete`, `swap from=N -> cancel`
- `eob-touch: arrow forward press`, `arrow forward repeat n=N`, `arrow forward stop n=N released|left area|ignored (modal)|blocked`
- `eob-touch: memorize row=N highlighted=M` (`row=-1` means the tap missed every listed spell and was ignored)
- `eob-touch: confirm tap x=N y=M` (game coordinates of a click in a Yes/No prompt; a tap outside both buttons is ignored)
- `eob-touch: menu tap item=N` (row index of a press in a simple menu such as character creation; `-1` means off every row)
- `eob-touch: saveslot page up|down press offset=N`, `repeat n=N offset=N`, `stop n=N offset=N` (`offset` is the first listed slot before the page is applied, or after it for `stop`)
- `eob-touch: automap open level=N`, `automap up|down|back tap`, `automap up|down|back cancel` (released off the button), `automap close level=N block=N dir=N` (#70)
- `eob-touch: movement arrows|swipe pad` (Preferences change), `pad box x=N y=M w=W h=H` or `pad unavailable (arrow panel not recognised)` (play field load), `pad up|down|left|right -> forward|back|turn-left|turn-right` (command sent and flashed), `pad tap|ambiguous|timeout|up|… dx=N dy=M -> none` (stroke rejected), `pad … -> none (busy)` (a command was still waiting), `pad … -> none (swap)` / `-> none (modal)` (gated), `pad lost release -> none` (#33)

**Memorize/pray spell list (#34).** Stock code adds the *highlighted* spell on a list click and moves the highlight to the pointer only on the next frame, after a hover. A tap has no hover, so it counted the previously tapped spell. In touch mode a list tap now selects and counts the spell under the finger (`EoBTouch::memorizeTapRow`); taps on empty rows or the 8-pixel left margin do nothing. Keyboard `+`/`-`/arrows, page tabs, CLEAR and EXIT are unchanged. `tests/test_eob_memorize_menu.py` compiles the real `runMemorizePrayMenu` and `mapPointToEntry` from `gui_eob.cpp` against a stub engine and scripts each frame's input and pointer position. It shows stock code counting the previous spell for the reported taps, the touch path counting the tapped spells, off-list taps doing nothing, and identical results with touch mode on and off for mouse hover-then-click, keys, page tabs, CLEAR, EXIT/ESC and SegaCD. The stub does not run the backend's touch-to-event path or draw the menu. Greg reported that physical taps worked in both menus on the combined candidate; see the [device evidence](build.md#memorize-and-pray-touch-check-34). Other list menus remain unverified on hardware.

**Yes/No prompts (#52).** `GUI_EoB::confirmDialogue2` draws the text-style Yes/No prompt used when saving over an existing slot (also EOB2 character generation and Darkmoon). Stock code reads the pointer before polling the frame's input, then checks a click against that old position. A tap moves the pointer and clicks in the same frame, so the first tap was ignored or counted as the button pointed at before: No then Yes registered No, and No needed two taps. In touch mode a click is now checked where the tap landed; a tap between or outside the buttons does nothing. Keyboard Y/N/Enter/Space/arrows and mouse hover-then-click are unchanged, as is the button-style `confirmDialogue`. `tests/test_eob_confirm_dialogue.py` compiles the real `confirmDialogue2` against a stub engine with scripted per-frame input; it reproduces the stock behavior with touch mode off and checks that each first tap registers the tapped button with touch mode on. It does not cover drawing or the backend event path. Greg reported that the prompt worked on the combined #52/#53 candidate; see the [device evidence](build.md#save-overwrite-yesno-touch-check-52). EOB2 character-generation and Darkmoon prompts remain unverified on hardware.

**Simple menus: no stale touch hover (#61).** `GUI_EoB::simpleMenu_process` drives EOB1 character creation (race/sex, class, alignment) and the title menu, and the EOB2 main and utility menus. Stock code hit-tests the pointer on every frame and moves the highlight to the row under it, which is mouse hover. A touchscreen has no hover: after a tap the pointer stays where the finger lifted, so the next menu highlighted the row under the previous screen's tap without being touched. In touch mode the menu now hit-tests only on a fresh press (left or right button down), so a parked pointer, a finger still down from the previous screen and its lift change nothing; a fresh tap, including at the same spot, selects on the first try. The initial focus row and keyboard navigation/Enter are unchanged and are no longer overridden by a parked pointer. Touch mode off keeps stock mouse hover. The pointer is not warped. `tests/test_eob_simple_menu.py` compiles the real `simpleMenu_process` against a stub engine with scripted per-frame input; it reproduces the stock highlight with touch mode off. It does not cover drawing or the backend event path. Greg accepted the Waveshare play test; Sunton and EOB2 menu paths remain unverified on hardware. See the [device evidence](build.md#simple-menu-stale-touch-highlight-61). The camp menu's separate hover scan is unchanged.

**Save/load slot list page buttons (#53).** The save, load and transfer dialogs (`GUI_EoB::selectSaveSlotDialog`) list slots 0–989, `_numSlotsVisible` at a time (6 in the DOS code; 5 on SegaCD). The bottom-left `NNN/989` counter is the highlighted slot's number out of the highest slot. Stock code scrolls only with Up/Down at the list edges, PageUp/PageDown (KP7/KP1) or the mouse wheel, all clamped at both ends; there is no on-screen control. In touch mode (not SegaCD) the dialog draws ▲ and ▼ buttons, in the stock button frame and GUI colours, in the bottom bar between the counter and Cancel:
- **Tap** a button to page up or down by `_numSlotsVisible`. The press is passed to the stock PageUp/PageDown branch, so clamping (first slot 0 to `990 - _numSlotsVisible`), the slot refresh and the counter are stock. At an end the press does nothing; the list does not wrap.
- **Hold** to repeat, after `eob_touch_repeat_delay_ms` and then every `eob_touch_repeat_step_ms`. Repeat stops on release, when the finger leaves the button's area, or on any new press. The button is drawn pressed while held.
- **Touch areas** fill the bar from just right of the counter to just left of Cancel, from the row below the last slot row to the dialog's bottom edge, split in half. `EoBTouch::saveSlotPageArea` derives them from the visible-row count, row pitch, measured counter width and Cancel position, so they never overlap a slot row or Cancel. On the Sunton each area is about 34×24 game pixels (about 11×8 mm).
- **Unchanged:** row taps still act on press on the row under the finger, as in stock (no #34-style stale highlight: stock reads the pointer in the same frame); Cancel, keyboard and wheel input; SegaCD; and everything with touch mode off.
- `tests/test_eob_save_slots.py` compiles the real `selectSaveSlotDialog`, `getHighlightSlot` and page-button helpers from `gui_eob.cpp` against a stub engine and scripts each frame's input, pointer and button state. It checks the page step, clamping at both ends, hold-repeat timing, stopping when the finger leaves, a row tap after paging, Cancel, SegaCD, and identical key/wheel results with touch mode on and off. The stub does not draw or run the backend touch path. Greg reported that the page buttons "look great" on a combined play-check image (2026-11-28); see the [device evidence](build.md#saveload-slot-page-buttons-check-53). The specific steps he exercised and the visible-row count (5 reported earlier, versus 6 in the DOS code) were not reported.

**Compass map (#70, optional feature).** ScummVM's EOB enhancement includes a full-screen automap (`automap` option, on by default for DOS), but it opens only with Tab and closes only with Esc/Tab, so a touch-only player cannot use it. In touch mode (not SegaCD):
- **Open:** tap the compass. The live automap button (index 99, stock size 0×0) gets the compass plate, game x 72–175, y 121–175 inclusive, which holds both games' compass art and no other button in the main, inventory or stats lists. It fires on release, and only after a press on the same button, so a drag in from an arrow does nothing; x 68–71 stays dead next to the arrows. While the spellbook covers the plate (`_updateFlags`) the area is off. With `automap=false` there is no button 99, so the compass stays inert. Opening from the inventory or stats view returns the panel to the play field, as stock Tab does.
- **On the map:** a stone column left of the map holds three square buttons, **Up**, **Down** and **Back**, drawn in the map's own stone and gold palette with a raised bevel that inverts while pressed, in the spirit of the games' menu buttons. On the Waveshare's 1280×720 overlay the column is 142 px wide and each button 120 px square; the parchment fills x 172–930 with 19 px cells (the full 32×32 floor, limited by height) and the legend panel x 940–1260, so the column, map and legend do not overlap (#75; before the fix the legend started at x 788 and covered the map's right edge). A tap acts on release over the button it pressed; a release elsewhere cancels. `checkInput()` with no button list returns 0 for a release (`GUI_EoB::processButtonList` drops it), so the loop treats the left button no longer being held after a button press as the release, at the pointer position `checkInput()` just updated. Up/Down step to the nearest *visited* floor (Up towards level 1). With none that way the button is shown unavailable: a flat, sunken slot in darker stone with its arrow and label carved in stone colours instead of gold (dimmed gold alone was too subtle on the device); they are passed to the stock Down/Up key branches, so floor loading is upstream code. Back is passed as Escape: the loop restores the party's floor, block and facing as stock, then the game pointer returns to the compass tap rather than keeping overlay coordinates. Held items are untouched (the map never changes the hand item).
- **Unchanged:** Tab/Esc/Up/Down keys; the map's own drawing, legend and fog; the live minimap, side bands and settings are not part of this change. With touch mode off the map is exactly upstream.
- **Limits:** the labels are English only (the map's other strings have EN/DE). While the map is open the game cursor, including a held item, may still be drawn by the backend at its last overlay position, as in stock. The same engine code runs on the Sunton (800×480 overlay: 88 px column, 74 px buttons), but only the Waveshare was built; neither board has been checked on hardware.
- `tests/test_eob_touch.py` covers the compass area (both games' art, no arrow overlap), button geometry, hit tests, floor stepping against the upstream loop and tap resolution. `tests/test_eob_automap_touch.py` compiles the real `clickedAutomap` loop against a stub engine with scripted taps and keys: releases return 0 as in Kyra's real `checkInput`; Back closes with level, block and facing restored and no input left over; Back waits for the finger to lift; floor buttons browse only visited floors and are disabled at the ends; releases off a button and taps on the map do nothing; keys behave the same with touch on and off; touch off is stock. A second test compiles the real `drawTouchButtons` onto a pixel buffer and checks that unavailable buttons have no gold and no raised bevel while available and pressed ones keep gold. Neither draws the map nor runs the backend touch path; the font is stubbed.

**Swipe pad movement option (#33).** Tap **Camp > Preferences > Movement** to switch between **Arrows** and **Swipe pad** (touch mode, low-res EOB1/EOB2; not SegaCD, hi-res or hi-colour builds). It defaults to **Arrows**, the stock six buttons with the enlarged areas and hold-repeat above. The choice is saved at once (`eob_touch_move_pad`, application domain, flushed to disk) and applied to the play field when the camp menu closes. Choosing **Arrows** again restores the six stock arrows, their hit areas and hold-repeat. There is no mode control on the dungeon screen.
- **The pad (Swipe pad mode):** the arrow panel is replaced by one raised panel drawn from the game's own arrow art: the arrow face colour, its one-pixel light/dark bevel, and the stock **forward**, **back**, **turn left** and **turn right** glyphs copied from the running game's play field (forward/back in place, the turn glyphs centred on the sides; no strafe glyphs). Nothing is stored in the repository; `EoBTouch::layoutMovePad` measures the panel each time the play field is loaded (`gui_drawPlayField`). EOB1 DOS: box x 5–63, y 128–161 (59×34 game px, about 18×11 mm on the Waveshare). If the arrow art is not recognised (for example an EOB2 layout that does not match), the log says `pad unavailable` and the stock arrows stay.
- **Commands:** a one-finger stroke that *starts* in the pad area (the former arrow envelope, game x 0–67, y 121–175) is decided at release: **up** = one step forward, **down** = one step back, **left/right** = one quarter-turn. The start-to-release displacement must reach `eob_touch_swipe_distance` (20 game px) on its major axis, with that axis at least 1.5× the other, within `eob_touch_swipe_max_ms` (1000 ms). Taps, jitter, holds, diagonals, out-and-back strokes and slow strokes do nothing. The stroke may end anywhere (view, compass, message row); its press and release never reach any other control. There is no strafe, repeat or backlog: one stroke sends at most one stock arrow callback, at most one command waits, and further strokes while it waits are dropped (`busy`). A stroke counts only if its press and release are polled by the main loop (`touch_updateMovePad`, `checkInput(_activeButtons, true)` or the frame delay, i.e. while Kyra's `_isSaveAllowed` is set), with no intervening nested poll. Nested polls cancel a waiting command or invalidate an open stroke even when no events arrive; after a movement callback, queued events are polled as nested input so strokes accumulated while it was busy are also dropped (`nested`). Other input stays queued normally. Swipe again once the game is idle. Strafe remains available in Arrows mode and from the keyboard.
- **Feedback:** each accepted command shows the panel pressed (bevel inverted) with only its glyph, shifted one pixel, for `eob_touch_pad_flash_ms` (250 ms). It is drawn before the move runs, so a step into a wall still flashes. Rejected strokes do not flash.
- **Gating:** the pad requires the hidden arrows in the active list and no touch keyboard. EOB1 and EOB2 dialogue choices read presses directly without replacing that list, so the pad yields while the choice loop is waiting (#84). Even the left-most option can receive a tap over the pad; returning to the dungeon restores normal swipe input. During a party swap the pad still swallows touches but sends nothing. The camp menu and automap retain their own controls. The spellbook behaves as with the arrows. Commands are dispatched from the main loop only, never from a nested input loop.
- **Lost releases:** strokes are captured as events arrive (`interceptPointerEvent`, called by `KyraEngine_v1::updateInput` before an event is queued), so a quick flick whose press, move and release arrive in one poll is still one command. If another loop polls the release away (for example a screen shake), the stroke is dropped when the button state shows the finger is up, or when the next press arrives; it never fires twice and never leaks to another button.
- **Unchanged:** the 3D view acts on touch-down in both modes (doors, items, held items, long-press); hands, portraits, compass map (#70) and everything else; real mouse and keyboard input; touch mode off. Right-button presses on the pad area are swallowed (no hidden right-click strafe).
- **Limits:** a click-to-continue prompt that keeps the arrow list active ignores taps and strokes on the pad area (tap elsewhere to continue). EOB2 pad layout and the Sunton are unverified on hardware; the corrected candidate's rapid-swipe and "more" prompt checks have not been individually reported. An earlier 3D-view swipe prototype for #33 (held view presses until release) was dropped in favour of this option so view taps stay immediate; see D-020.
- `tests/test_eob_move_pad.py` compiles `eob_touch.h` to check the stroke classifier (directions, threshold, ratio, timeout, taps), the pad area, the layout and the idle/flash rendering on a synthetic arrow panel with EOB1 geometry. A loop harness compiles the real `setTouchMovePad`, `touch_findActiveButton`, `touch_movePadShown`, `touch_movePadOwnsArea`, `touch_movePadLive`, `touch_setupMovePad`, `touch_drawMovePad`, `touch_refreshMovePad`, `beforeInputPoll`, `interceptPointerEvent` and `touch_updateMovePad` from `gui_eob.cpp` against a stub engine whose `updateInput` intercepts as Kyra does and whose `checkInput` stand-in acts on arrow/view presses and compass releases. It checks one command and flash per direction, flash before the move (blocked step), rejected strokes without flash, strokes ending on other controls, one-poll flicks, flicks and presses during a move dropped rather than replayed (including events not polled until after the callback), empty prompt polls cancelling pending and in-progress strokes, fresh strokes and unrelated view input after a callback, eaten releases, right button, view taps and keys, gating, Arrows mode, unrecognised art, and switching both ways with persistence and reload. A table test checks the Preferences row keeps the stock button indices. The stub does not run the real button list, menus, drawing or backend touch path. **Hardware:** the first candidate (`bb131b4a`, before the nested-loop drop) was flashed to the Waveshare and booted with the pad set up; on that image Greg reported the swipe pad "works good" but not clearly better than the buttons, so it stays a non-default option (Arrows remains the default). The corrected queued-input/nested-loop candidate (`db10053d946`) was flashed, booted and resumed on the Waveshare, and Greg reported "swipe pad feels good"; he did not individually report the rapid-swipe and prompt checks. EOB2 and the Sunton are unverified.

**Verification**
- **Verified:**
  - Host tests: `tests/test_eob_touch.py` covers press classification, arrow tiling and repeat timing. `tests/test_eob_memorize_menu.py` runs the memorize/pray menu loop with scripted input, `tests/test_eob_confirm_dialogue.py` the Yes/No prompt, and `tests/test_eob_save_slots.py` the save/load slot dialog. `tests/test_touch_gesture.py`, `tests/test_panel_map.py` and `tests/test_host_device.py` cover the backend and tooling.
  - SBX firmware build with the ESP-IDF v6.1.1 toolchain.
  - Vendor audit against the pristine tree.
  - On Sunton EOB1 using **serial-injected** input, the four available characters' top and bottom hand taps selected the correct slots. A weapon long-press picked it up; taps placed it in the same or another character's hand; moving beyond the tolerance cancelled a hand press. Face taps opened inventory, including with an item held. Name/face long-presses started swaps; taps completed swaps between both populated rows or cancelled on the same character or empty area.
  - Held movement repeated in a corridor and stopped on release or a wall; a turn repeated at the slower interval. Leaving an arrow, opening the spellbook, and pressing the camp menu's covered arrow area stopped or avoided repeat as appropriate. Enlarged areas above and below the artwork, the left border, the right-border hand and an inventory-screen border arrow responded.
  - Injected right-button input opened a spellbook and started/completed a name-strip swap. CRC-validated screenshots showed a multicoloured held-weapon cursor and its disappearance on placement; they also showed injected keyboard movement and text. The text was entered into an empty save-name field and cancelled without saving.
- **Not yet verified:**
  - Physical GT911 tap latency, multi-finger rejection and gesture feel; sustained combat and walking; physical panel stability. Injected input does not test the physical recogniser.
  - EOB2, desktop and touch-mode-off regression; the two unoccupied party positions; potion, bow/sling, food and Detect Magic interactions; other cursor colours against desktop; NPC dialogue and overlay border behavior.
- **Desktop SBX harness: pending.** The pinned sandbox lacks the needed SDL/headless tooling, whose installation requires approval under §7.1. Running the games also needs a data location Greg approves; the microSD stays read-only and game data must not be copied into the repository, firmware, CI or published artifacts. The device loop in [build.md](build.md#touch-controls-device-loop) is the available automated path until then.

## 1. Where this lives

Implement the hand, arrow and cursor features **in the EOB engine code**, behind a touch-mode switch, not as touch zones in the backend.

**Why in the engine**
- **It knows which buttons are live.** The arrows share screen space with other UI: the camp menu draws over the same bottom-left area (`clickedCamp` backs up 0,120,176,48), and NPC dialogue boxes cover y 121–199 (`gui_drawDialogueBox`). Touch zones in the backend would steal taps there; engine button lists don't.
- **It knows whether an item is on the cursor** (`_itemInHand`), which decides what a tap on a hand should do.
- **It already works out which hand was hit** (top or bottom), from `charBoxCoords.weaponSlotY`.

**How engine changes are delivered**
- This work starts after #26 merges. ScummVM is then vendored by `git subtree` under `third_party/scummvm`. Follow the "Changing vendored ScummVM" rules in AGENTS.md and `docs/scummvm.md`; don't write `.patch` files.
- Edit the engine directly and make one `scummvm:` commit per feature (hands, arrow repeat, arrow hit areas, cursor), each with its rationale, so it can be reviewed and reverted on its own. Keep backend changes in `main/` in separate commits.
- Add each change to the downstream modifications record, and check the delta against the pristine tree as AGENTS.md describes.
- Keep the diffs narrow. Touch-mode logic should be easy to find, for example in clearly named helpers and early-returns guarded by the touch-mode flag.

**Touch mode switch**
- On when `g_system->hasFeature(OSystem::kFeatureTouchscreen)` is true. **The backend must start reporting it.** `EspGraphicsManager::hasFeature` currently returns true only for `kFeatureNoQuit` and `kFeatureCursorPalette`. First confirm the pinned tree defines that feature and that it is queried through the graphics manager. If not, use the closest equivalent and record it.
- Overridable with the ConfMan key `eob_touch_controls` (true or false), so everything can be tested in desktop ScummVM with a mouse, where the left button stands in for a finger.
- **With touch mode off, behaviour must be identical to stock ScummVM.**

**What the backend does** (game-agnostic; no per-game-ID branches)
- Tap: a left-button press and release at the finger position, with accurate timing. The engine measures long-presses itself.
- Drag: a left-button press, mouse moves, release.
- **No** long-press-to-right-click conversion and **no** drag-to-two-clicks conversion. The current backend already does neither; keep it that way. Doing it in both places would fire actions twice.
- **No two-finger right click** (revised 2026-11-24). The original spec asked for a two-finger tap to send a right click, reusing the chord state machine from the paused #7 work-in-progress (`main/touch_gesture.c`, commit `9590bc2`), which held every single-finger press up to `TOUCH_CHORD_MS` waiting for a second finger. The audit in §2.1 shows every right-click action already has a tap or long-press equivalent in touch mode, so Greg removed the fallback.
  - The first finger is authoritative. It sends a left press immediately on contact, moves with that finger, and releases when it lifts.
  - Extra contacts are ignored. If the first finger lifts while others remain, nothing new starts until every finger is up, so a leftover finger can't trigger a stray click.
  - Right click still works from a real mouse (desktop) and from `0x23 MOUSE` injection.
- Treat touches that land in the side borders as being on the game's nearest edge column; see §4.3.

## 2. Character hands and portraits

### 2.1 Current behaviour

From `gui/gui_eob.cpp`:

- **`clickedWeaponSlot`** picks the top or bottom hand by comparing the mouse Y with `guiSettings()->charBoxCoords.weaponSlotY`.
  - Left click → `gui_processWeaponSlotClickLeft`: pick up, put down or swap the item.
  - Right click → `gui_processWeaponSlotClickRight`: use the item. That means attack with a weapon (or punch with an empty hand), open the spell menu from a spellbook or holy symbol, drink a potion, read a scroll, use a wand.
- **Every button here fires on the press, not the release.** Verified in the pinned tree, in `processButtonList`, `resource/staticres_eob.cpp` and `_buttonList1`/`_buttonList7`:
  - Flag `0x100` means a left press triggers the button; `0x1000` means a right press does.
  - The engine therefore can't tell a tap from a long-press unless the touch hook holds the action back.
- **`clickedCharPortraitDefault`** covers the whole 63×50 character box and accepts either button. It only selects that character (`_updateCharNum`) and returns 0, so the button underneath also runs.
- **`clickedCharPortrait2`** covers the 33×33 face and accepts either button. It opens the inventory screen; a right click does the same as a left click.
- **`clickedCharNameLabelRight`** covers the 63×8 name strip and accepts the **right button only**.
  - It starts a place swap and switches to swap mode (`_buttonList7`).
  - Swap mode keeps only two kinds of button: the name labels (still right-only) and `clickedAbortCharSwitch`, which covers the whole portrait panel and accepts either button.
  - So a second **right** click on another name completes the swap, and **any left click cancels it**.
  - Movement and the 3D view don't respond during swap mode.
  - A left press on the name strip never reaches this callback; it only selects the character.
- **The name strip is only 8 game px tall**, about 19 panel px or 2.6 mm on the Sunton. That's too small for a reliable long-press on its own.
- **ScummVM's `mousebtswap` option** ("Fight Button L/R Swap": left button attacks, right button picks up items) is offered for EOB1 and EOB2 DOS.
  - It is read **only** in `clickedWeaponSlot`, so it affects only the hands.
  - It still can't provide a long-press, because the hand action fires on the press.
  - The touch hook calls `gui_processWeaponSlotClickLeft`/`Right` directly, so ignore `mousebtswap` in touch mode and leave it working as before when touch mode is off.
- **Nothing else in EOB1 or EOB2 depends on the right button.**
  - These all treat a right press exactly like a left one:
    - every other playfield, inventory, spellbook, camp and cast-target button;
    - menus, dialogue buttons and "more" prompts;
    - most character-generation screens.
  - Two places accept only the left button: the character-generation portrait picker and the save/load slot list. A right click there does nothing.
  - So only the hands and the name strips need touch equivalents for the right click, and §2.2 provides them. No two-finger right click is needed.

### 2.2 Touch rules (touch mode on)

| Where | Situation | Gesture | Result |
|---|---|---|---|
| Hand slot | Nothing on the cursor | **Tap** | **Use or attack** (the right-click action) |
| Hand slot | Nothing on the cursor | **Long-press** | **Pick up** the item (the left-click action); it attaches to the cursor at the finger |
| Hand slot | Item on the cursor (`_itemInHand != 0`) | Tap or long-press | Place or swap (the left-click action, unchanged), dispatched **immediately** on press with no long-press wait |
| Face | Any | Tap | Unchanged: open the inventory. In touch mode it fires on release, because the face also takes a long-press. |
| Name strip | Any | Tap | Unchanged: selects the character (stock left-click behaviour) |
| Name strip or face | Any | **Long-press** | **Start the place swap** (the right-click name-strip action). The face is included because the name strip is too small, and a right click on the face only repeats the left-click action. |
| Another character's box, while a swap is in progress | Any | Tap or long-press | **Complete the swap.** Stock swap mode cancels on any left click, so this needs a small touch-mode change in `clickedAbortCharSwitch`. |
| The same character or an empty part of the panel, while a swap is in progress | Any | Tap | Cancel the swap (unchanged) |
| Hand slots on the inventory screen | Any | Tap | Unchanged. On that screen they're ordinary inventory slots that pick up and place, as on desktop. No long-press. |
| Anywhere | Second or later finger while one is down | Any | Ignored. The first finger stays in control; there is no two-finger right click. |
| Anywhere | Right button (real mouse on desktop, or `0x23 MOUSE` injection) | Any | Keeps its desktop meaning. The touch mapping applies only to left presses. |

**No drag gesture.** After a long-press picks an item up, lifting the finger does **not** drop it. The item stays on the cursor, as with a normal click in EOB, and the **next tap** places it wherever it should go (another hand, the floor, thrown into the 3D view, or an inventory slot or the eat slot after tapping a face to open that inventory). EOB's existing tap-to-pick-up and tap-to-drop handling everywhere else stays exactly as it is.

**Gesture definitions** (all configurable, §6)
- **Long-press:** held for at least **450 ms** without moving more than **8 game pixels** (about 2.6 mm on the Sunton).
- **Tap:** released before the long-press time, still over the same slot. If the finger moves away and is released outside the slot, nothing happens.
- **Feedback:**
  - for a long-press on a hand, the item lifting onto the cursor (with the game's own pickup sound, if it plays one; audio is #8);
  - for a tap on a hand, the game's own result: the attack, or greying the hand for its cooldown.
  - No new drawing.

**Implementation notes**
- The action is decided **on release or when the long-press time is reached, whichever comes first**. A tap therefore fires on release, roughly 100 ms after the press. That's acceptable.
- Hook the **left** press on the hands, the face and the name strip.
  - Don't hook `clickedCharNameLabelRight`; it never receives a left press.
  - Either hook `clickedCharPortraitDefault`, which runs first for the whole box, or hook the hand and face callbacks plus a name-strip hit test.
  - Long-press must not affect any other button. Everything else keeps acting immediately on press, including the arrows (§3).
- One way to do it: when a hand, face or name strip is pressed in touch mode, poll input (`updateInput()` plus short delays) until the left button is released or the threshold passes, then dispatch the matching action. Polling briefly blocks the game loop, but only for at most 450 ms, and only during a deliberate long-press. A non-blocking state machine in the main loop is fine instead.
  - Record the choice in `docs/decisions.md`.
  - Keep the tap-or-long-press decision (elapsed time, movement, still inside the slot) in a small pure helper so it can be unit-tested without the game.
- Don't swallow other input while waiting; leave it queued.
- All six party positions must work, including the NPC row (positions 5 and 6), using the corrected `weaponSlotY` coordinates the engine already uses.
- A hand on cooldown (greyed) does whatever the original right click does then. Don't change that.
- **Completing a swap:** in touch mode, `clickedAbortCharSwitch` checks the press position against the six character boxes (the coordinates of buttons 0–3, 90 and 91).
  - If the box holds a valid character (`testCharacter(i, 1)`) other than `_exchangeCharacterId`, run the same completion code as the second branch of `clickedCharNameLabelRight`. Move that code into a shared helper rather than copying it.
  - Otherwise cancel, as stock ScummVM does.

## 3. Hold to repeat on the movement arrows

### 3.1 The arrows (DOS, from the button table in `resource/staticres_eob.cpp`, `initButtonData`)

| Arrow | x, y, w, h (game px) |
|---|---|
| Turn left | 3, 128, 21, 16 |
| Forward | 24, 128, 21, 16 |
| Turn right | 45, 128, 21, 16 |
| Strafe left | 3, 144, 21, 16 |
| Back | 24, 144, 21, 16 |
| Strafe right | 45, 144, 21, 16 |

The arrow-to-action mapping follows the game's arrow block (top row turns and steps forward, bottom row strafes and steps back). **Confirm it against the button key codes and actions in the engine, and confirm the coordinates for EOB2.** EOB2 is expected to use the same table, but check.

### 3.2 Behaviour

- **The press acts immediately,** exactly as today.
- **Keep holding:** after an initial **350 ms**, repeat that arrow's action every **250 ms** for steps (forward, back, strafe) and every **400 ms** for turns.
- **Stop** when the finger lifts or leaves that arrow's touch area (§4). Sliding onto another arrow doesn't start a new repeat; lift and press again.
- **No backlog.** Trigger a repeat only after the previous move has been processed. When the party is blocked or the game is busy, holding mustn't queue extra moves that run after release.
- **Only while the play-field buttons are active.** Never repeat in the camp menu, dialogue boxes, the spell menu or any other modal screen. The engine knows this from its active button list.
- The Kyra GUI already tracks held-button states (`_flagsMouseLeft` / `_flagsMouseRight` values in `GUI_EoB` input handling). Reuse that if it fits; otherwise track the held arrow in the main input loop.
- Keyboard input is unchanged.

## 4. Larger invisible touch areas for the arrows

### 4.1 Areas

Stretch the arrows' **touch areas only** (not their drawing) into the empty space around the arrow block, while the play-field buttons are active.

| | Column x 0–23 | Column x 24–44 | Column x 45–67 |
|---|---|---|---|
| **Row y 121–143** | Turn left | Forward | Turn right |
| **Row y 144–175** | Strafe left | Back | Strafe right |

**Why these limits**
- **Top, y 121:** the 3D view and its floor-click buttons (`clickedSceneDropPickupItem`, for example at 0,102,88,18) end at y 119.
- **Right, x 67:** other buttons start at x 68 (for example 68,121,18,10). The compass is further right (from x 77 in EOB1).
- **Bottom, y 175:** the message lines start around y 176–180.
- **Verify** against the full list of play-field buttons that are active at the same time in both games, including with the inventory open. Shrink any area that overlaps a live button.

### 4.2 Sizes on the Sunton

The Sunton draws the 320×200 game at **2.4×** into 768×480, with 16-pixel black borders on the left and right (`EspGraphicsManager` keeps the aspect ratio and centres the image). On this 5" panel one game pixel is about **0.33 mm**.

| | Drawn arrow (21×16) | Area width (24 / 21 / 23 px) | Area height (top 23 px / bottom 32 px) |
|---|---|---|---|
| Sunton 5" (2.4×) | 6.9 × 5.2 mm | 7.8 / 6.9 / 7.5 mm, plus about 2.2 mm of border on the left column (§4.3) | 7.5 / 10.5 mm |

The arrows are already contiguous, so the middle column can't widen. Most of the gain is in height, and at the outer edges. Waveshare boards are deprioritized, and their sizes have not been rechecked.

### 4.3 Implementation notes

- In touch mode, after `_buttonDefs` is built, enlarge the six arrow entries. The engine already patches entries after building the table (for example `eob1SpellbookButtonDefs`), so this follows an existing pattern.
- **If the engine also uses those rectangles to draw the pressed-arrow highlight,** keep a separate hit rectangle instead, so drawing stays at the real arrow position.
- A press anywhere in an enlarged area behaves exactly like pressing the real arrow. Hold-to-repeat (§3) uses the enlarged area for "still on the arrow".
- **Border clamping (backend).** `mapPanelPoint` currently drops touches in the side borders. Map them to the nearest game column instead, so x 0 on the left and x 319 on the right. Keep dropping touches outside the panel, and do the same for any top or bottom border that a future layout adds.
  - This turns the 2.2 mm left border into extra area for the turn-left and strafe-left arrows.
  - It is game-agnostic and harmless when nothing is at the edge.
  - It applies only while a game is running, not in the overlay.

## 5. Cursor

### 5.1 Current behaviour (the original game's design)

- **Holding nothing:** the cursor is the game's normal pointer, item icon 0 from the game's graphics (`_itemIconShapes[0]`), with its hotspot at the top-left (0,0). It's set at engine start-up (`engine/eobcommon.cpp`, around line 644) and again by `setHandItem(0)`.
- **Holding an item:** `setHandItem` (`engine/eobcommon.cpp`, around line 1015) sets the cursor to that item's own icon, the same picture as in the inventory, with its hotspot at the centre (8,8).
- **Detect Magic:** while it's active, magical items use a light-blue overlay or tint (`applyBluePal`).
- In the DOS versions, those two places are the only cursor changes (other `setMouseCursor` calls are FM Towns or Sega CD only).

### 5.2 Touch mode: hide the pointer, keep the item cursor

- In touch mode, when **nothing is held**, set a **fully transparent** cursor instead of icon 0, at both the start-up call and in `setHandItem` when the item is 0.
- When an item is held, use the item's icon exactly as now, including the Detect Magic tint.
- **Don't** do this with `showMouse()` / `hideMouse()`. Kyra balances those calls across many screens; swapping the cursor shape is self-contained.
- The backend needs no knowledge of which cursor is showing; it just draws whatever the engine sets.
- With touch mode off, the normal pointer is unchanged.

### 5.3 Fix the held-item colours (confirmed port bug)

Greg's build shows the held-item cursor as a solid yellow shape. In the original, a held item appears in its **normal colours**: the same picture as in the inventory, and only tinted blue under Detect Magic.

**Cause:** `EspGraphicsManager::drawCursorInto` (`main/esp-graphics.cpp`) deliberately paints every non-key-colour cursor pixel bright yellow. This was added during bring-up to make the dark DOS pointer visible.

**Fix (backend):**
- Draw cursor pixels through a palette. Use the cursor palette when the engine has set one and it is enabled; otherwise use the current game palette.
- Check how `kFeatureCursorPalette` is reported and toggled. The backend says it supports the feature, but ignores `_cursorHasPal` when drawing.
- Keep the key-colour transparency. Make sure a fully transparent cursor (§5.2) draws nothing and costs nothing.
- Remove the yellow override completely. If the plain pointer ends up too dark with touch mode off, accept that, because it is hidden in touch mode anyway.
- Compare against desktop ScummVM: load the same save and pick up a weapon, a potion and a scroll. Also include a magical item with Detect Magic active.

## 6. Settings

ConfMan keys, per game. The defaults are compiled in and are starting points to tune in playtests. Settings persistence on the device is #11, so none of these keys is required on the device.

| Key | Default | Meaning |
|---|---|---|
| `eob_touch_controls` | the touchscreen feature | Master switch for everything in this spec |
| `eob_touch_longpress_ms` | 450 | Long-press time |
| `eob_touch_move_tolerance` | 8 | Maximum movement in game px for a tap or long-press |
| `eob_touch_repeat_delay_ms` | 350 | Hold time before arrows start repeating |
| `eob_touch_repeat_step_ms` | 250 | Repeat interval for forward, back and strafe |
| `eob_touch_repeat_turn_ms` | 400 | Repeat interval for turns |
| `eob_touch_swipe_distance` | 20 | Minimum swipe-pad stroke length in game px (#33) |
| `eob_touch_swipe_max_ms` | 1000 | Longest swipe-pad stroke; slower strokes do nothing (#33) |
| `eob_touch_pad_flash_ms` | 250 | How long an accepted swipe-pad command stays flashed (#33) |
| `eob_touch_move_pad` | false | Movement: Swipe pad instead of Arrows; set from Preferences (#33) |

## 7. Testing

### 7.1 Where tests run

- **Desktop ScummVM** (logic and visuals):
  - Build the vendored `third_party/scummvm` source, with our changes, as an SDL build **inside SBX**, following the repository's container rules. Run it headless, for example under Xvfb with scripted mouse input, and capture screenshots.
  - Use `eob_touch_controls=true`, with the left mouse button standing in for the finger.
  - Don't build or run on the host. If the sandbox needs extra packages or network access, ask first.
  - This is the first piece of desktop test tooling; #16 builds on it later.
- **Game data:**
  - Use only Greg-provided EOB1/EOB2 data at a location he approves.
  - Never copy game files into the repository, CI, firmware or published artifacts. Greg's SD card stays read-only.
- **Device (Sunton), automated:**
  - Add a timed press to the host tool, such as `press --hold-ms N`, using the existing `0x20 TOUCH` down, wait, up sequence. Keep `0x23 MOUSE` for right-click regression.
  - Add engine debug messages for touch decisions on a dedicated debug channel. For example: `eob-touch: hand char=2 slot=top tap -> use`, `long-press -> pickup`, `arrow forward repeat n=4`, and `ignored (modal)`.
  - Tests assert on those messages and on screenshots, so **no human needs to watch the panel**.
- **Playtest (Greg):** feel only.

### 7.2 Checklists

**Hands and portraits** (EOB1 on device and desktop; EOB2 on desktop)
- [ ] Tapping a melee weapon attacks; tapping a bow or sling fires; tapping a spellbook or holy symbol opens the spell menu; tapping a potion drinks it; tapping an empty hand punches.
- [ ] Long-press picks up the item from a hand. With an item on the cursor, a tap places or swaps it.
- [ ] Top and bottom hands are hit correctly for all six party positions.
- [ ] A face tap opens the inventory, including with an item on the cursor. Feeding by placing food on the inventory's eat slot still works.
- [ ] Long-press on a name strip or face starts a swap; tapping another character completes it; tapping the same character or an empty part of the panel cancels it. This works for all six positions.
- [ ] Tapping a face still opens the inventory. On the inventory screen, the hand slots still pick up and place on a tap.
- [ ] Putting a second finger down while one is touching does nothing: no attack, no swap and no extra click. Lifting the first finger releases the press, and the leftover finger does not start a new one.
- [ ] A quick tap never picks up; a long-press never attacks.

**Arrows** (EOB1 on device and desktop; EOB2 on desktop)
- [ ] Holding forward walks steadily and stops on release with no extra steps afterwards, including when walking into a wall.
- [ ] Holding a turn arrow turns at the slower rate.
- [ ] Taps 1–2 mm outside the drawn arrows (inside the areas in §4.1) work, including in the left border.
- [ ] No stolen taps in the camp menu, NPC dialogue boxes, the spell menu, the inventory, floor clicks at the bottom of the 3D view, or the message area.

**Swipe pad (#33)** (not yet verified on hardware)
- [ ] **Camp > Preferences > Movement** shows **Arrows**. Tap to switch to **Swipe pad**. After **Done**, the pad replaces the arrows and the choice survives a reboot.
- [ ] Swipe up/down/left/right on the pad: one step forward/back or one turn each, with a brief pressed flash of the matching glyph; into a wall it still flashes once and bumps once.
- [ ] Taps, short jitter, diagonals and slow strokes on the pad do nothing and do not flash; a stroke ending on the compass or view opens or picks up nothing.
- [ ] Doors, floor items and a held item in the 3D view act on touch-down in both modes.
- [ ] Switching back to Arrows restores all six arrows, strafe and hold-repeat. The camp menu, spellbook and automap redraw cleanly in both modes.

**Cursor** (EOB1 on device and desktop; EOB2 on desktop)
- [ ] In touch mode, no pointer is visible when nothing is held: in the dungeon, the inventory, the camp menu, character creation and the main menu.
- [ ] Picking up an item shows its icon as the cursor. Placing it hides the cursor again.
- [ ] Held items appear in the same colours as in desktop ScummVM, for at least a weapon, a potion and a scroll, plus a magical item with Detect Magic active.
- [ ] With touch mode off, the normal pointer appears as usual.

**Backend**
- [ ] `kFeatureTouchscreen` is reported; the physical tap latency is recorded.
- [ ] Side-border touches map to the edge column; the overlay is unaffected.

**Regression**
- [ ] With touch mode off, mouse and keyboard behaviour is identical to stock ScummVM.
- [ ] With touch mode on, keyboard controls and injected serial text and keys still work.

**Playtest (Greg)**
- [ ] Fight a few encounters on the Sunton using taps only. Does attacking feel immediate, and is long-press reliable?
- [ ] Walk a long corridor by holding forward.

## 8. Documentation and decisions

- Commit this spec as `docs/touch-controls.md` and keep it current. Add the player-facing gesture guide to README or `docs/build.md`, following the existing documentation entry point.
- Update `docs/decisions.md`:
  - **Resolve D-004 (movement-pad handedness):** there is no separate movement pad. The game's own arrows, on the left, are used with enlarged hit areas.
  - **Add a decision for the touch mapping:** tap to use, long-press to pick up, hold to repeat. Record the polling or state-machine choice and the removal of the two-finger right click.
- Document the device test loop (timed presses, debug log assertions, screenshots) and the desktop SBX harness, with inputs and outputs, limits, and troubleshooting.

## 9. Out of scope for v1

- Dragging items out of hands and between slots (picking up is long-press for now).
- Swipe movement on the 3D view (#33 chose an optional swipe pad in place of the arrows instead; see "Swipe pad movement option" above).
- Attack-all, quick-cast and any other new helpers.
- The on-screen keyboard (#9).
- Remaining touch audit after v1 (#10): spell menus, the camp flow, character creation and other modal screens.
