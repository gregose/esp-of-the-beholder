# Decision log

Record decisions that change implementation scope or constraints here. Recommendations below are proposals unless marked accepted by Greg. Do not contact upstream projects; record possible upstream-worthy work here for Greg to decide and handle.

## 2026-11-17 — M0

### D-001 — Use Docker SBX for development

- **Status:** Accepted by Greg.
- **Decision:** All builds and tooling run inside Docker SBX. USB flashing/debugging remain on the host. Do not mount credentials or enable GitHub/MCP forwarding.
- **Implementation recommendation:** Use `docker.io/espressif/idf:v5.5.5` as the SBX template, pinned for this ARM64 environment to child image digest `sha256:0a952afa7b3fce016bc894a1b0cde98efb6027c4c95dd2fa6a94f6d7fee93e17`. Source `$IDF_PATH/export.sh` in each build command. Git commit/push stays on the host. The template and export flow were verified in the M0 sandbox.
- **Evidence:** `v5.5.5` exists and matches tab5adv's documented IDF; `release-v5.5.5` does not. Public repository/source downloads succeeded without changing network policy. The IDF template uses Ubuntu 24.04, Python 3.12.3, and IDF 5.5.5 on ARM64.

### D-002 — Flashing and serial access

- **Status:** Open; recommendation for approval before M1.
- **Question:** Which host flashing approach should the project use? Is an RFC2217 serial bridge from SBX acceptable?
- **Recommendation:** Start with a host-side script that flashes the merged image and captures serial logs to the shared worktree. Do not expose the serial device over RFC2217 unless Greg explicitly approves it and the network binding is narrow. Browser flashing remains an alternative if host tooling proves cumbersome.
- **Constraint:** Never flash or change partitions destructively without asking first.

### D-003 — Product ScummVM source baseline

- **Status:** Open; decide at M1 before project code.
- **Finding:** T-Deck, Espressif `esp32p4-ev`, and tab5adv's matched source all report ScummVM `2.9.0git`; the brief's latest stable source is `v2026.4.0` / version `2026.4.0`. T-Deck's Kyra/EOB S3 build succeeded only with temporary build shims; Espressif's P4 build hit a bootloader/partition-offset limit; tab5adv's P4 build stopped on a warning-as-error in `tab5-crt.h`.
- **Recommendation:** Treat T-Deck as a time-boxed S3 spike reference and tab5adv/Espressif as P4 references. Prefer the current `v2026.4.0` as maintained product source, porting only the minimal backend pieces. If that blocks reaching the first dungeon, allow a short-lived `2.9.0git` spike, but record a migration decision before M6.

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
- **Recommendation:** Defer the choice until the P4 board and power measurements are confirmed. Only add a battery indicator if the chosen board exposes a reliable measurement.

### D-008 — Game editions and languages

- **Status:** Open; needed before detector/playtest coverage is fixed.
- **Question:** Which DOS versions of EOB1/2 does Greg own (GOG, floppy, or CD), and in which languages?
- **Recommendation:** Use Greg's own target editions for SD detection and representative playtests; use a desktop-created save for the first dungeon only if it matches the selected ScummVM source version.

### D-009 — Zoom layout, overrides, and keyboard hook

- **Status:** Deferred design candidates, not requirements.
- **Recommendation:** Start with the full-screen integer-scaled layout. At M8, evaluate a dungeon zoom layout, an engine hint versus a heuristic, optional SD layout overrides, and `GUI_EoB::getTextInput` for automatic keyboard invocation. Keep a user-selectable full-screen fallback, and do not let these designs block M3/M4.

### D-010 — Hardware target and P4 details

- **Status:** Confirm before M7.
- **Recommendation:** Keep the Sunton S3 as the owned spike target and the Waveshare P4 5-inch as the primary product target. Before P4 work, confirm the purchased SKU, chip revision, pin/timing assumptions, audio enable, buttons, and battery sensing. Any change to targets needs Greg's approval.

### D-011 — EOB3 priority and upstream work

- **Status:** Deferred until M12.
- **Recommendation:** Keep EOB3/AESOP last and separate from Kyra. Record any upstream-worthy changes here; Greg decides whether to pursue them. The agent must not file upstream issues/PRs or post to upstream forums/trackers.
