# EOB touch controls

The DOS games use native touch hit regions when `eob_touch_controls` is on (default on a touchscreen). With touch mode off, stock ScummVM controls apply. The [development guide](build.md#serial-screenshots-and-diagnostics) describes input injection and verified capture.

| Target | Gesture |
|---|---|
| Character hand | Tap to use; hold to pick up. With an item on the cursor, contact places or swaps it immediately. Lifting a finger after pickup does not drop it. |
| Portrait/name strip | Tap a portrait for inventory or a name to select that character. Hold either to start swapping party positions, then tap another character to complete the swap. Tap the same character or an empty spot to cancel. |
| Movement arrows | Tap to move or turn; hold to repeat. The hit regions are larger than the drawn controls. |
| Menus and confirmations | Touch selects visible rows or buttons; use visible page controls in save/load lists. |
| Inventory and dungeon | Touch acts at the finger; the normal pointer is hidden in touch mode but a carried item remains visible. |

## Swipe pad movement option

**Camp > Preferences > Movement** switches from **Arrows** (default) to **Swipe pad**, persisted as `eob_touch_move_pad`. Start on the pad and use a deliberate stroke: up/down advances/backs up, left/right turns. The engine consumes only gestures that start on the live pad, rather than delaying ordinary dungeon taps. The pad is inactive under modal UI. It does not repeat or strafe.

## Compass map

Tap the visible compass to open the touch automap where the game supports it. Use the on-map controls to change levels and close it. The compass hit region and map state belong to the engine, not the board. Verify the compass opens only in the intended play context; check level paging, close, and that touches do not leak into dungeon movement.

## Implementation and regression checks

The first physical contact is authoritative. Emit the normal press without waiting for gesture classification, map panel coordinates through `panel_map`, and let Kyra classify actions in game pixels. Hand holds poll within their handler; movement repeat runs without blocking and stops on release, region exit, modal entry or loss of the active movement UI. Keep generic GUI overlay input separate from the game's native touch controls.

Defaults are 450 ms and 8 game pixels for `eob_touch_longpress_ms` and `eob_touch_move_tolerance`; arrow repeat starts after 350 ms and repeats at 250 ms for movement or 400 ms for turns. A swipe needs at least 20 game pixels within 1000 ms. Real or injected right-click retains its desktop meaning.

Run the relevant `test_eob_*`, `test_touch_gesture.py` and `test_panel_map.py` tests in SBX. On a device authorized for testing, check quick tap versus hold, drag cancellation, arrow repeat at a boundary, and that the swipe pad never captures a tap outside it. Check memorize/pray, save overwrite Yes/No, menu highlight reset, paging, and map close when editing menu behavior. Use neutral saves for captures. Serial injection exercises handlers, not physical touch feel or calibration.
