# Native EOB touch keyboard

The keyboard runs inside `GUI_EoB::getTextInput`, draws in game space, and feeds the existing text editor. It is not a ScummVM launcher widget or a backend overlay. A `Common::TextEntryScope` tells the backend when input should be routed as text; physical and serial key/text commands continue to work even with the keyboard hidden.

| Prompt | Initial state | Cancel |
|---|---|---|
| DOS character naming, both games | Open | Hidden: stock Escape keeps the typed name |
| EOB1 manual check | Collapsed on each attempt so the clue remains readable | Stock Escape |
| Save naming, both games | Open | Cancels slot naming |

Press highlights a key, sliding changes the highlight, and release commits; release outside cancels. **DEL** repeats after 400 ms and every 100 ms thereafter. **123 / ABC** change pages, **DONE** sends Return, and **HIDE** sends nothing: the prompt, draft, caret and page remain intact. Reopen using **KEYBOARD** or the text field; the reopening press never types and other touches cannot reach the game while the prompt is active.

The renderer is gated to DOS, excluding ZH_TWN. `eob_touch_keyboard=true` opts in; otherwise it follows the touchscreen feature and `eob_touch_controls`. An explicit `false` forces it off. Allocation failure for the underlay logs a warning and falls back to stock input.

To add a renderer, wrap the prompt with `TextEntryScope` and `Common::TouchKeyboard::Core::begin`/`end`. Route down/move/up, update the core on each pass, resync the cursor after edits and translate `popAction()` into the existing edit path. Keep engine-specific layout and drawing out of `common/`.

Run `test_eob_touch.py` and the relevant input tests in SBX. In [device verification](build.md#serial-screenshots-and-diagnostics), check save and character names, manual-check clue visibility after wrong answers, hide/reopen without typing, DEL repeat, physical/serial input, and that Cancel obeys each prompt's stock semantics. Save-name hide/reopen was checked on legacy hardware; do not assume all prompt paths have been validated on both boards.
