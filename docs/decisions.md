# Decision log

Record decisions that change implementation scope or constraints here. Recommendations below are proposals unless marked accepted by Greg. Do not contact upstream projects; record possible upstream-worthy work here for Greg to decide and handle.

## 2026-11-17 — M0

### D-001 — Use Docker SBX for development

- **Status:** SBX is accepted by Greg; M1 verified and pinned the Sunton build image.
- **Decision:** All builds and tooling run inside Docker SBX. USB flashing/debugging remain on the host. Do not mount credentials or enable GitHub/MCP forwarding.
- **Decision:** Pin `docker.io/espressif/idf:v6.1.1` at `sha256:4cdef32c405221e80ef70e7b00f2ae38231f9c269aec2fb96dc56de7acbe3a9d`, use the bundled compiler, and source the actual image's `$IDF_PATH/export.sh` inside SBX. M1 observed `idf.py --version` as ESP-IDF v6.1.1, Xtensa GCC `15.2.0`, and IDF support for ESP32-S3 and P4. A clean minimal ESP32-S3 build and the project foundation build succeeded. The M0 `v5.5.5` tag/digest remains historical evidence, not the product pin. Git commit/push stays on the host.
- **Evidence:** Official [ESP-IDF v6.1.1 release](https://github.com/espressif/esp-idf/releases/tag/v6.1.1), [ScummVM v2026.4.0 release](https://github.com/scummvm/scummvm/releases/tag/v2026.4.0), target source directories in the IDF v6.1.1 tag, and Docker Hub tag metadata. Public downloads succeeded without changing network policy.

### D-002 — Flashing and serial access

- **Status:** Host-only flash and serial tooling verified on the dedicated development board. RFC2217 remains unapproved.
- **Decision:** Greg authorized flashing, erasing and changing the on-board flash layout of this dedicated Sunton development device without repeated approval; its existing flash contents need not be preserved. Confirm the board's identity before writing if it is ambiguous. Other devices still require appropriate approval before destructive writes. This authorization does not cover formatting or deleting an SD card or game files.
- **Constraint:** Do not expose the serial device over RFC2217 unless Greg explicitly approves it and the network binding is narrow.

### D-003 — Product ScummVM source baseline

- **Status:** Pinned for the product baseline; M1 verified the official release/tag.
- **Finding:** Official ScummVM `v2026.4.0` was the latest release on 2026-11-17. T-Deck, Espressif `esp32p4-ev`, and tab5adv's matched source all report `2.9.0git`; their M0 build results are historical integration evidence only.
- **Decision:** Start from official ScummVM `v2026.4.0`, peeled commit `7d2709da5136866589f7602f5f5a7b17de03420e` (official latest release endpoint and remote tag verified 2026-11-17). Use existing ports as backend references, not automatic version baselines. Diagnose concrete compile/runtime issues and fix integration first. Only use an older version for an evidenced blocker, change one dependency at a time, and record the reason and route back. Do not repeat an exhaustive historical-diff survey or old-port build suite as a prerequisite. M1 records the source pin; it does not compile or integrate ScummVM.

### D-004 — Movement-pad handedness

- **Status:** Open; recommendation.
- **Question:** Should the movement pad default to the left thumb?
- **Recommendation:** Yes. Make handedness configurable later if playtests justify it; test the default on the Sunton before finalizing layout.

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
- **Recommendation:** Start with the full-screen integer-scaled layout. At M8, evaluate a dungeon zoom layout, an engine hint versus a heuristic, optional SD layout overrides, and `GUI_EoB::getTextInput` for automatic keyboard invocation. Keep a user-selectable full-screen fallback, and do not let these designs block M3/M4.

### D-010 — Maintained Sunton and optional P4

- **Status:** Sunton maintained-target guidance accepted; final hardware choice remains open.
- **Decision:** Keep the Sunton ESP32-8048S050 maintained and tested from the first increments; it may be the final hardware. The P4 5-inch and 7-inch are optional additions, not required purchase gates.
- **Recommendation:** At M5, Greg chooses whether to continue on Sunton or add a P4 based on playtests and measured S3 limits. Preserve Sunton drivers/build coverage if P4 is added. Before optional P4 work, confirm SKU, chip revision, pin/timing assumptions, audio enable, buttons, and battery sensing. Any target change or waived product requirement needs Greg's approval.

### D-011 — EOB3 priority and upstream work

- **Status:** Deferred until M12.
- **Recommendation:** Keep EOB3/AESOP last and separate from Kyra. Record any upstream-worthy changes here; Greg decides whether to pursue them. The agent must not file upstream issues/PRs or post to upstream forums/trackers.

### D-012 — Authorization to begin implementation

- **Status:** Authorized by Greg after this documentation revision.
- **Direction:** Greg instructed: “update the plan and docs with this guidance and then begin.”
- **Decision:** Once this revision is committed, M1 may begin under the revised plan without another plan-approval wait. Keep the planning PR documentation-only; implementation proceeds in its separate M1 session.

### D-013 — M1 firmware and serial tooling baseline

- **Status:** Implemented in M1; its ScummVM deferral was completed by the M3 integration below.
- **Decision:** Build a small ESP32-S3 startup firmware with a maintainable IDF project boundary. At M1, keep ScummVM pinned but defer integration to M3. Use a compact merged raw image and a sidecar manifest containing source commit/tree identity, IDF/compiler identity, flash offsets, image size, and SHA-256. Prepare host USB tools separately from SBX and require explicit confirmation before writing the merged bootloader/partition/app image.
- **Protocol:** Version 1 uses `EB` framing, a bounded payload, sequence numbers and ACK/error opcodes, CRC32, 800×480 RGB565 screenshot chunks, and touch/key/text commands. Screenshot conversion and protocol tests run in SBX. The target endpoint and all device behavior are M2.
- **Evidence and limits:** M1 produced a 235,536-byte merged image; the application binary is 0x29810 bytes. The device reported 16 MB flash, accepted the merged image and booted M1; its module marking remains unverified. Default IDF partition layout is not a product decision. No runtime heap, screenshot, touch, or input behavior was tested.

### D-014 — M2 board identification and touch reset

- **Status:** User photos show the `ESP32-8048S050` PCB marking and an unpopulated R17; `TF1 V1.2` is visible by the card slot but its meaning is not established. The module memory suffix and touch-controller chip marking are not legible. Pin mapping, PSRAM and peripherals require runtime checks.
- **Finding:** The [ESP3D S050C board reference](https://esp3d.io/esp3d-tft/version_1x/hardware/esp32-s3/sunton-50-8048/) describes GT911 INT as disconnected by default and connected to GPIO18 only when R17 is bridged. It also distinguishes audio wiring across board revisions. Do not assume GPIO18 can select the touch address: the M2 probe leaves GPIO18 untouched, resets via the candidate reset pin, and probes both GT911 addresses. Poll touch and establish actual reset/address behavior before any future audio enablement.
- **SD protection:** Greg reports game files under `games/`. The M2 smoke check uses an explicitly write-protected FatFS disk adapter: its write callback always returns `RES_WRPRT`, and no format or game-file copy is performed.

### D-015 — M3 ScummVM integration and patch format

- **Status:** Pinned-source build, EOB1 target selection, engine-data loading, intro visibility, and serial character-name entry are verified on the board; see `docs/build.md` for image-specific limits.
- **Decision:** Keep ScummVM `v2026.4.0` at `7d2709da5136866589f7602f5f5a7b17de03420e`. Carry target changes as small unified patches under `patches/scummvm/`, applied only to a clean checkout after `git apply --check`; reject dirty, mismatched, or differently patched source instead of accepting string-replaced variants. Include per-patch and aggregate SHA-256 values in the source-cache key and firmware manifest. Keep engine behavior changes narrow; build only Kyra's EOB subengine, disable full detection and the unused MT-32 emulator, and use the null mixer.
- **Data and runtime boundary:** Run recursive Kyra EOB1 detection only under ESP_PLATFORM and only from `/sdcard/games`. SD access and ScummVM filesystem nodes refuse writes; LittleFS receives only ScummVM's `kyra.dat`. Never stage or bundle user game data.
- **Evidence and limits:** Clean pinned source accepted the patch series and the firmware linked. PSRAM-first allocation and a static read buffer eliminated the observed engine-data allocation failure in bounded device logs. Greg saw the intro or title and character generation and briefly reported a steady panel on an earlier candidate; CRC-checked captures show the intro on a later candidate and automated character creation and dungeon entry on the latest. A frame-sync timeout recovered on the latest boot. Sustained physical stability and a true power-cycle restart remain unverified. See `docs/build.md` for exact hashes and memory observations.
