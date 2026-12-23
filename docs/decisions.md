# Architecture and design decisions

The firmware runs the DOS editions of Eye of the Beholder I and II through the vendored ScummVM Kyra engine. The Waveshare ESP32-P4-WIFI6-Touch-LCD-5 is the player-facing platform. Sunton ESP32-8048S050 remains supported in code and is still the default build selector. The [development guide](build.md) explains how to work on either board.

| Boundary | Ownership and rationale |
|---|---|
| Board support | `main/board.h` owns hardware startup and screenshots; `main/board_display.h` owns logical geometry and presentation. Board-specific pins, buses, display, touch, SD and audio drivers stay in their CMake source group. Game, native UI, filesystem policy and protocol code must not branch by board. |
| Video | `scummvm_backend` reports a `scanout_source_t` and source-space damage. `display_present` and `scanout_fill` compose the game, cursor and generic overlay; the board owns placement, buffers and push. Keep EOB's native UI in game pixels, not in the generic overlay. |
| Input | `device_input`, `touch_gesture` and `panel_map` handle physical contacts and coordinate transforms. Kyra owns hand/portrait semantics, modals, movement and the native keyboard because only the engine knows its active hit regions. Non-touch input retains stock behavior. |
| Storage | DOS game files are read-only under SD `games/`. Saves and selector `resume-*` records live in SD `beholder/saves/` in stock ScummVM format, so a card moves between handhelds and desktop ScummVM. The firmware writes only below SD `beholder/` and LittleFS `/scummvm-data`, which keeps `kyra.dat` and preferences. No save falls back to flash. See [Where saves live](boot-ux.md#where-saves-live). Never package user game data. Boot scans supported games and disables absent options. |
| Audio | Common PCM handling feeds board-owned output. Waveshare uses ES8311; do not copy Sunton's MAX98357 assumptions or board-specific timings. |
| Engine source | Build the pinned source out of tree without patches or upstream fetches. Keep downstream edits small and recorded, and preserve subtree ancestry so pin updates are auditable. See [ScummVM workflow](scummvm.md). |

## Display and validation

The Waveshare draws in 1280×720 logical landscape, rotating into a 720×1280 portrait panel with pure-C `panel_rotate`; touch applies the inverse. Sunton draws at 800×480 with VSYNC restart off. Do not copy its bounce-buffer or cache assumptions to the Waveshare. Its shutdown handler blanks the backlight and requests panel Display Off before software restart; hardware reset and power loss can bypass that handler.

The [Waveshare vendor BSP and schematic](https://github.com/waveshareteam/ESP32-P4-WIFI6-Touch-LCD-5/tree/8f7f3fc60c31701c4382f3adf60da64c1ed06dd1) (BSP 1.0.4) are the reference for panel timings, power and pinout. The component lock pins the HX8394 panel driver. Physical upright orientation and matching touch were checked on the primary board; that check does not establish smooth full-frame fades or long-session stability.

Track damage independently for each destination buffer, including the inactive one. Invalidate both on geometry/source changes or uncertain swaps. Compare palette contents, not pointers, and report in-place cursor changes. Validate multi-frame pixel equivalence and work counts with `test_scanout_fill.py`; validate rotation and inverse mapping with `test_panel_rotate.py`. Those checks and framebuffer screenshots do not prove physical timing or sustained panel stability.

## Browser installer

The installer in `web/` is a static Web Serial page bundled by `tools/package_installer.py`, which pins `esptool-js` and its other dependencies with `web/package-lock.json`. It targets only the Waveshare board. See the [development guide](build.md#browser-installer) for delivery, debugging and tests.

| Module | Responsibility |
|---|---|
| `main.js` | Page flow, mode choice (First-time install or Update), erase consent, progress, `?debug=1` trace panel |
| `device.js` | P4 loader: ROM/stub handshake, security and identity checks, baud switch and fallback, flash probe, write, digest, restart |
| `firmware.js` | Manifest and payload validation: image checksum, layout SHA-256 and MD5, revision pinning |
| `installer_zip.js` | Validates and loads a downloaded build ZIP in the browser before any USB connection |
| `serial_trace.js` | Sanitized per-attempt trace and allowlisted failure reasons |
| `torches.js` | Decorative animation |
| `test.js` | Node test suite, bundled and run against the staged sites during packaging |

Safety invariants. Change them only with matching tests in `web/test.js`:

- **Fail closed.** Any unexpected reply, chip or revision mismatch, security flag (secure download, secure boot), changed device identity, flash capacity other than 32 MB, invalid flash ID or payload check stops the session before writing.
- **Connecting never writes.** Identification, security checks and the flash probe repeat on the RAM stub after any baud change and again immediately before the write.
- **Update is app-only.** It runs only when the on-device partition-table checksum exactly matches the build's table. It never falls back to a layout write. **First-time install** writes the full image and requires explicit erase consent because it replaces saves.
- **Verify on the device.** After writing, the stub's flash MD5 over exactly the written range must match the local payload. This checks transfer integrity, not provenance, and there is no bulk readback.
- **No automatic write retry or replay.** The installer never resends a write by itself, on the same connection or after a reconnect. One prepared session allows one write. After a failed or unverified Update, the only retry is a new write started by the user: reconnect the same board, keep the same cached app, and the installer reruns every identity, security, flash, payload and partition-table check before writing. First-time install has no retry path.

**Link speed.** Some boards failed during the RAM stub stage when the ROM link ran directly at high speed, so the ROM handshake and stub upload always run at 115200. The installer then asks the stub to switch to 921600, requires its acknowledgment, reopens Web Serial at the new rate and repeats the stub security and identity checks, because the reopen can reset the board. Only a recognised link failure during this preflight steps down through 460800, 230400 and 115200. Write and verification failures never change speed.

## Runtime policy

Treat any Waveshare start as a possible abrupt power loss; USB transitions with a battery fitted and the POWER button can interrupt gameplay. [Boot and saving](boot-ux.md) describes the two independent controls. Keep the saved preference key `game_autosave` and per-game `resume-*` files compatible.

### Battery and audio

The Waveshare battery estimator (`CONFIG_BEHOLDER_BATTERY_STATUS`) samples the existing GPIO20 voltage divider. Show a coarse voltage level, not charge percentage, a charging state or a battery-presence claim. USB can raise the reading; unknown or unstable input shows `?` during play. Upward transitions are deliberately slower than downward transitions. The board draws the estimate only when the right letterbox margin fits it, without scaling or covering game art; full-panel overlays hide it. Confirm battery and USB states separately and do not adjust the calibration offset without a meter comparison. Charger status/fault detection is not implemented.

The Waveshare audio task downmixes stereo to mono through `audio_pcm` and uses an ES8311/NS4150B sink for the `SPK` header. Touch and codec share one I2C bus. Keep the I2S ISR safe during flash writes so gameplay saves do not interrupt it. The player setting `device_volume` is application-wide and presented only where supported; upper levels can clip on loud input. For audio changes run `test_audio_pcm.py` and listen during gameplay and saving; logs alone do not measure loudness or speaker clipping. Sunton still uses the null mixer.

### Idle and animation pacing

Idle polling yields only when the game would otherwise busy-poll: keep input and presentation responsive and keep diagnostics off the per-frame path. Exercise `test_idle_yield.py` and `test_eob_anim_pacing.py` for pacing changes; validate physical timing rather than inferring it from host tests.
