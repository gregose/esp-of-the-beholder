# Decision log

Record decisions that change implementation scope or constraints here. Recommendations below are proposals unless marked accepted by Greg. Do not contact upstream projects; record possible upstream-worthy work here for Greg to decide and handle.

## 2026-11-17 — Initial project decisions

### D-001 — Use SBX for development

- **Status:** SBX is accepted by Greg; the Sunton build image is verified and pinned.
- **Decision:** SBX means the `sbx` CLI connected to its own local `sandboxd` daemon, not the host Docker CLI/runtime, Colima, Docker Desktop, or `docker compose`. All builds and tooling run inside SBX; USB flashing/debugging and Git operations stay on the host. Do not mount credentials or enable GitHub/MCP forwarding. If SBX fails, stop and report rather than substituting a runtime; ask Greg before widening network policy.
- **Decision:** Pin `docker.io/espressif/idf:v6.1.1` at `sha256:4cdef32c405221e80ef70e7b00f2ae38231f9c269aec2fb96dc56de7acbe3a9d`, use the bundled compiler, and source the actual image's `$IDF_PATH/export.sh` inside SBX. Verification reported ESP-IDF v6.1.1, Xtensa GCC `15.2.0`, and IDF support for ESP32-S3 and P4. A clean minimal ESP32-S3 build and the project foundation build succeeded. The historical `v5.5.5` tag/digest is not the product pin. Git commit/push stays on the host.
- **Evidence:** Official [ESP-IDF v6.1.1 release](https://github.com/espressif/esp-idf/releases/tag/v6.1.1), [ScummVM v2026.4.0 release](https://github.com/scummvm/scummvm/releases/tag/v2026.4.0), target source directories in the IDF v6.1.1 tag, and Docker Hub tag metadata. Public downloads succeeded without changing network policy.

### D-002 — Flashing and serial access

- **Status:** Host-only flash and serial tooling verified on the dedicated development board. RFC2217 remains unapproved.
- **Decision:** Greg authorized flashing, erasing and changing the on-board flash layout of this dedicated Sunton development device without repeated approval; its existing flash contents need not be preserved. Confirm the board's identity before writing if it is ambiguous. Other devices still require appropriate approval before destructive writes. This authorization does not cover formatting or deleting an SD card or game files.
- **Constraint:** Do not expose the serial device over RFC2217 unless Greg explicitly approves it and the network binding is narrow.

### D-003 — Product ScummVM source baseline

- **Status:** Pinned for the product baseline; the official release/tag was verified on 2026-11-17.
- **Finding:** Official ScummVM `v2026.4.0` was the latest release on 2026-11-17. T-Deck, Espressif `esp32p4-ev`, and tab5adv's matched source all report `2.9.0git`; their historical build results are integration evidence only.
- **Decision:** Start from official ScummVM `v2026.4.0`, peeled commit `7d2709da5136866589f7602f5f5a7b17de03420e` (official latest release endpoint and remote tag verified 2026-11-17). Use existing ports as backend references, not automatic version baselines. Diagnose concrete compile/runtime issues and fix integration first. Only use an older version for an evidenced blocker, change one dependency at a time, and record the reason and route back. Do not repeat an exhaustive historical-diff survey or old-port build suite as a prerequisite.

### D-004 — Movement-pad handedness

- **Status:** Resolved by #7 (D-018); playtest pending.
- **Question:** Should the movement pad default to the left thumb?
- **Decision:** There is no separate movement pad. The game's own arrows, on the left of the screen, get enlarged invisible touch areas and hold-to-repeat, so they fall under the left thumb. Revisit handedness only if playtests justify it.

### D-005 — Public firmware binaries

- **Status:** Open; decide before any public binary release.
- **Question:** Will Greg publish firmware binaries?
- **Recommendation:** Do not publish binaries until the corresponding GPLv3-or-later source and build instructions can be made available with them. No game data may be bundled; `kyra.dat` is engine data and may be included.

### D-006 — Enclosure scope

- **Status:** Open; recommendation.
- **Question:** Is a case/enclosure in scope?
- **Recommendation:** Treat enclosure design as a separate project so it does not delay a playable build.

### D-007 — Battery selection

- **Status:** Deferred.
- **Question:** Which battery is Greg planning?
- **Recommendation:** Defer the choice until the final target is selected and its power measurements are confirmed. Only add a battery indicator if the chosen board exposes a reliable measurement.

### D-008 — Game editions and languages

- **Status:** Open; needed before detector/playtest coverage is fixed.
- **Question:** Which DOS versions of EOB1/2 does Greg own (GOG, floppy, or CD), and in which languages?
- **Recommendation:** Use Greg's own target editions for SD detection and representative playtests; use a desktop-created save for the first dungeon only if it matches the selected ScummVM source version.

### D-009 — Zoom layout, overrides, and keyboard hook

- **Status:** Deferred design candidates, not requirements.
- **Recommendation:** Start with the full-screen integer-scaled layout. Evaluate a dungeon zoom layout, an engine hint versus a heuristic, optional SD layout overrides, and `GUI_EoB::getTextInput` for automatic keyboard invocation. Keep a user-selectable full-screen fallback.

### D-010 — Maintained Sunton and optional P4

- **Status:** Superseded by D-016: Sunton is the sole current focus.
- **Decision:** Keep the Sunton ESP32-8048S050 maintained and tested from the first increments; it may be the final hardware. The P4 5-inch and 7-inch are optional additions, not required purchase gates.
- **Recommendation:** Preserve Sunton drivers/build coverage if P4 is added. Before optional P4 work, confirm SKU, chip revision, pin/timing assumptions, audio enable, buttons, and battery sensing. Any target change or waived product requirement needs Greg's approval.

### D-011 — EOB3 priority and upstream work

- **Status:** Deprioritized; tracked in [issue #20](https://github.com/gregose/esp-of-the-beholder/issues/20).
- **Recommendation:** Keep EOB3/AESOP last and separate from Kyra. Record any upstream-worthy changes here; Greg decides whether to pursue them. The agent must not file upstream issues/PRs or post to upstream forums/trackers.

### D-012 — Authorization to begin implementation

- **Status:** Authorized by Greg after this documentation revision.
- **Direction:** Greg instructed: “update the plan and docs with this guidance and then begin.”
- **Decision:** The initial planning revision authorized implementation without another plan-approval wait. The planning PR remained documentation-only; implementation proceeded separately.

### D-013 — Initial firmware and serial tooling baseline

- **Status:** Historical baseline; the later ScummVM integration is described below.
- **Decision:** Build a small ESP32-S3 startup firmware with a maintainable IDF project boundary. The first build pinned ScummVM but deferred its integration. Use a compact merged raw image and a sidecar manifest containing source commit/tree identity, IDF/compiler identity, flash offsets, image size, and SHA-256. Prepare host USB tools separately from SBX and require explicit confirmation before writing the merged bootloader/partition/app image.
- **Protocol:** Version 1 uses `EB` framing, a bounded payload, sequence numbers and ACK/error opcodes, CRC32, 800×480 RGB565 screenshot chunks, and touch/key/text commands. Screenshot conversion and protocol tests run in SBX. The device endpoint was implemented subsequently; current verification is in [build.md](build.md).
- **Evidence and limits:** The initial build produced a 235,536-byte merged image; the application binary was 0x29810 bytes. The device reported 16 MB flash, accepted the merged image and booted; its module marking remains unverified. Default IDF partition layout is not a product decision. That initial build did not test runtime heap, screenshot, touch, or input behavior.

### D-014 — Board identification and touch reset

- **Status:** The PCB is marked `ESP32-8048S050`; R17 is unpopulated. `TF1 V1.2` is visible by the card slot but its meaning, the module suffix, and the precise board revision are unconfirmed. Runtime checks confirmed the GT911, flash and PSRAM.
- **Finding:** The [ESP3D S050C board reference](https://esp3d.io/esp3d-tft/version_1x/hardware/esp32-s3/sunton-50-8048/) says that its GT911 interrupt is disconnected by default and connects to GPIO18 when R17 is bridged. This reference is for the S050C variant and is not proof of every detail on Greg's board; host access to the page succeeded, but its variant-specific wiring must not be generalized. The device check left GPIO18 untouched, reset the controller, and probed both GT911 addresses. Poll touch and confirm actual reset/address behavior before any future audio enablement.
- **SD protection:** Greg reports game files under `games/`. The SD smoke check uses an explicitly write-protected FatFS disk adapter: its write callback always returns `RES_WRPRT`, and no format or game-file copy is performed.

### D-015 — ScummVM integration and patch format

- **Status:** Historical integration decision; its source-management workflow was superseded by D-017. Pinned-source build, EOB1 target selection, engine-data loading, intro visibility, and serial character-name entry were verified on earlier images; see `docs/build.md` for image-specific limits.
- **Historical source workflow:** Carry target changes as small unified patches under `patches/scummvm/`, applied only to a clean checkout after `git apply --check`; reject dirty, mismatched, or differently patched source instead of accepting string-replaced variants. The patches were replayed as separate downstream commits in the #26 migration. Keep engine behavior changes narrow; build only Kyra's EOB subengine, disable full detection and the unused MT-32 emulator, and use the null mixer.
- **Data and runtime boundary:** Run recursive Kyra EOB1 detection only under ESP_PLATFORM and only from `/sdcard/games`. SD access and ScummVM filesystem nodes refuse writes; LittleFS receives only ScummVM's `kyra.dat`. Never stage or bundle user game data.
- **Evidence and limits:** Clean pinned source accepted the patch series and the firmware linked. PSRAM-first allocation and a static read buffer eliminated the observed engine-data allocation failure in bounded device logs. Greg saw the intro or title and character generation and briefly reported a steady panel on an earlier candidate; CRC-checked captures show the intro on a later candidate and automated character creation and dungeon entry on the latest. A frame-sync timeout recovered on the latest logged boot. Greg later confirmed saving, hard power-cycling and loading on the last flashed image; the power-cycle boot was not captured in a log. Sustained physical stability remains unverified. See merged [PR #5](https://github.com/gregose/esp-of-the-beholder/pull/5) and [`docs/build.md`](build.md) for exact hashes, memory observations and validation limits.

## 2026-11-18 — Current hardware focus and issue roadmap

### D-016 — Sunton focus and issue roadmap

- **Decision:** Greg confirmed the 5-inch display is a good size and a speaker is attached. The Sunton ESP32-8048S050 is the sole focus until more boards are ordered, with a full, robust port including audio; do not silently waive requirements based on assumed S3 limits.
- **Update (2026-11-28):** Greg parked Sunton audio after the retry failed its listening checks; #8 is not fixed. See [Sunton audio findings](build.md#sunton-audio-findings-8).
- **Deferred:** Preserve Waveshare P4 5-inch, 7-inch and EOB3 work, but deprioritize them. Confirm hardware and wiring before enabling a future target or driving its audio pins.
- **Workflow:** The [tracking issue](https://github.com/gregose/esp-of-the-beholder/issues/22) and linked issues hold priorities and acceptance criteria. The [developer guide](build.md) records the issue workflow, hardware evidence and verification limits.

## 2026-11-23 — ScummVM subtree

### D-017 — Vendor ScummVM with preserved subtree ancestry

- **Status:** The pristine source import and three-patch tree-equivalence checkpoint are complete on the #26 work branch. Build/provenance integration is verified in the pinned SBX, a synthetic fresh-clone subtree update has been rehearsed, and the pre-#27 subtree app booted EOB1 and responded to injected gameplay input. The combined firmware has not been checked on the device; physical-panel stability, sustained play and a fresh clone of the eventual merged history remain unverified. This supersedes D-015's patch-authoring workflow, not its pin, data boundary, or historical evidence.
- **Decision:** Import the full pinned source using `git subtree --squash`; replay the existing changes as individually explained `scummvm:` commits. Later downstream edits are direct, minimal vendor-source changes, not exported patches. Prefer the backend in `main/` when feasible and keep imports/updates separate from functional changes.
- **Requirements:** Preserve subtree ancestry with **Create a merge commit** on import/update PRs; retain the pristine upstream tree ID in the lock, auditable downstream change notices, actual source provenance including dirty edits, and out-of-source builds. Keep upstream licenses and do not bundle game data. The [ScummVM procedure](scummvm.md) distinguishes verified migration steps from pending validation.
- **Evidence:** Import commit `1a107d16eed8f289e22d3bd180085401a574025c` has pristine tree `15648d3f185ec67c551fde20ad4223ab47bd2bd7`. The three downstream commits produce tree `76556d15c3bdea5526f2b56773d9a3dae236ae45`, independently reproduced from the pristine source by applying the three plain patches in order. At `01a00e2`, the out-of-source subtree build produced image `f1444cea23472dba11f6d7326d0a96b03503695db48d352ec42edd541ffaa906` with a clean ScummVM manifest; a fresh project clone matched the vendor hash, and a vendor edit was recompiled and recorded as dirty. See [`docs/build.md`](build.md).

## 2026-11-24 — Touch controls

### D-018 — EOB touch mapping in the engine, gestures in the backend

- **Status:** Implemented for #7 on top of merged main. Host tests, the SBX build and bounded serial-injected EOB1 device checks pass. Desktop, physical touch and playtest checks remain open; see [touch controls](touch-controls.md#implementation-status-v1-2026-11-24).
- **Decision:**
  - The backend stays game-agnostic. A tap is a left press and release at the finger, sent on contact with no wait. The first finger is authoritative and extra contacts are ignored. There is no two-finger right click and no long-press-to-right-click conversion: the pinned EOB1/EOB2 audit found that every right-click action has a touch-mode tap or long-press equivalent, so Greg removed the chord fallback (2026-11-24).
  - Touch mode follows `kFeatureTouchscreen`, overridable with `eob_touch_controls`. The EOB engine owns the game rules: tap a hand to use, long-press to pick up, long-press a face or name strip to swap, hold an arrow to repeat, enlarged arrow areas, and no pointer when nothing is held.
  - With touch mode off, the engine behaves as stock ScummVM.
- **Long-press:** polled inside the hand, face and name-strip handler (`updateInput()` every 5 ms, at most `eob_touch_longpress_ms`) rather than through a main-loop state machine. This blocks only during a deliberate press on those targets and keeps the change local. Queued events stay in place. The decision is the pure helper `EoBTouch::classifyPress`, which is unit-tested.
- **Arrow repeat:** runs from the main loop without blocking. It stops on release, on leaving the area, under a modal button list, or when a step leaves the party on the same block. It never queues moves ahead of drawing.
- **Hardware-agnostic:** engine touch logic is in 320×200 game pixels. The backend derives scale, letterbox and border clamping from panel and game sizes (`main/panel_map.c`), so a different panel, such as the Waveshare ESP32-P4, needs no change to the game rules.

## 2026-11-28 — Waveshare ESP32-P4 port

### D-019 — Waveshare ESP32-P4-WIFI6-Touch-LCD-5 as an explicit second board

- **Status:** Initial port (#18) implemented. Both boards build in the pinned SBX; on the device the P4 boots, mounts the game card read-only and runs EOB1 through character generation into dungeon movement. Greg accepted panel orientation/stability and touch mapping on 2026-11-28, and a serial-driven save/load to a new LittleFS test slot restored the saved view. Greg's short physical play test was accepted ("so far colors and quickness are much better than the sunton board"). Whole-panel flashes during flash writes were traced to the non-IRAM DPI/GDMA frame ISR and fixed with `CONFIG_LCD_DSI_ISR_CACHE_SAFE` + `CONFIG_DW_GDMA_ISR_IRAM_SAFE` in the P4 defaults only (no flash auto-suspend); Greg observed a steady picture with no flash when saving on the installed build. Greg subsequently confirmed all bring-up testing complete without providing further individual observations or timings. The recorded serial checks did not cover combat or save persistence across a power cycle, and debug-profile full-frame fades took roughly 110 ms; see [build.md](build.md#waveshare-esp32-p4-wifi6-touch-lcd-5-18).
- **Decision:** Add `BOARD=waveshare-esp32-p4-wifi6-touch-lcd-5` (`esp32p4`) with its own defaults, partitions, component lock and artifacts behind the existing `board.h`/`board_display.h` contracts; Sunton stays the default and unchanged. The board presents a 1280×720 logical landscape surface and rotates damaged rectangles into the portrait 720×1280 DSI panel in pure C (`panel_rotate`), with the inverse mapping for GT911 touch. Shared code gains only board-reported bounds (protocol input/screenshot limits) and compiler-derived ScummVM host flags, not pin or board conditionals.
- **Not adopted yet:** PPA rotation, cache/PSRAM tuning and Sunton bounce-buffer/restart settings, until measured correctness and benefit justify them. ES8311 audio follows a stable playable baseline.

## 2026-11-28 — Dungeon swipe navigation

### D-020 — Optional engine-side swipe pad in place of the arrows

- **Status:** Implemented for #33. Host tests and SBX builds pass. Greg's Waveshare tryout of the first candidate (`bb131b4a`, 2026-11-29): "swipe pad works good, just not sure its better than the buttons"; he chose to keep it as a non-default option, so Arrows stays the default for an unset preference and a saved Swipe pad choice is honoured. The later queued-input fixes in `db10053d946` were flashed and booted on the Waveshare, and Greg reported "swipe pad feels good"; he did not individually report the rapid-swipe and prompt checks. See [touch controls](touch-controls.md#implementation-status-v1-2026-11-24) ("Swipe pad movement option").
- **Decision:** Movement is a Preferences choice, **Arrows** (default, stock) or **Swipe pad**, persisted as `eob_touch_move_pad`. In Swipe pad mode one natively drawn pad replaces the six arrows and their hit areas in the same thumb area; strokes on it are classified in the engine and call the stock forward, back, turn-left or turn-right arrow callback once. The 3D view keeps stock touch-down taps in both modes. There is no mode control on the dungeon screen.
- **Mechanism:** `KyraEngine_v1::updateInput` offers each event to a new `interceptPointerEvent` hook before queueing it. EOB consumes a left press that starts on the live pad and everything up to its release, so no other control sees the stroke and no polling loop can lose a fast flick's press/release pair. The release decides the command (≥ `eob_touch_swipe_distance` 20 game px on a ≥ 1.5:1 dominant axis, within `eob_touch_swipe_max_ms` 1000); everything else does nothing. One command may wait; `runLoop` dispatches it before `checkInput()`, after flashing the pad for `eob_touch_pad_flash_ms` (250). A release polled away by another loop is detected from the button state or the next press and drops the stroke. No backlog: an input-poll hook invalidates open strokes and waiting commands whenever `_isSaveAllowed` is clear, even if the nested poll is empty. The pad also drains accumulated events as nested input immediately after a movement callback, which covers callbacks that did not poll while busy; non-pad input remains queued. Thus nested strokes are swallowed and dropped rather than replayed after a move or a "more" prompt. The pad is composed from the running game's own arrow panel (face colour, bevel, stock glyphs), measured when the play field loads; unrecognised art keeps the arrows.
- **Superseded first attempt:** classifying swipes that start on the 3D view (held view presses until release). It worked but made view taps act on release, could lose a fast flick's release to another poll loop, and put movement far from the thumb. Greg reviewed a mockup and chose the Preferences pad instead.
- **Rejected:** backend classification (needs game layout and modal state); a toggle on the dungeon screen (accidental switching, no space); swipe strafe and repeat (out of scope in #33).
