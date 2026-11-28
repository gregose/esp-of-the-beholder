# ESP of the Beholder: Engineering Context

This file preserves product and engineering context; it is **not** a roadmap or status tracker. Prioritized work and completion state live in the [GitHub roadmap issue #22](https://github.com/gregose/esp-of-the-beholder/issues/22). Put durable product decisions in [`docs/decisions.md`](docs/decisions.md) and verified build/device evidence in [`docs/build.md`](docs/build.md). Do not add milestone tables or status schedules here.

## Product and hardware context

The current goal is a robust, fully playable Eye of the Beholder 1 and 2 port on Greg's Sunton ESP32-8048S050 (ESP32-S3, 5-inch 800×480 RGB touchscreen). Greg confirmed the 5-inch size is good, and a speaker is attached. The Waveshare ESP32-P4-WIFI6-Touch-LCD-5 (5-inch 720×1280 MIPI-DSI, used in landscape) arrived on 2026-11-28 and is now the primary hardware platform; its initial port (#18) is an explicit `BOARD=waveshare-esp32-p4-wifi6-touch-lcd-5` build. The Sunton remains the default build and a maintained product; preserve its drivers, build coverage, and tests. P4 order: boot, display, touch, read-only SD, saves and silent EOB1 play first, then ES8311 audio; the 7-inch and other P4 boards are not targets.

Full playability includes comfortable touch, text entry, save/load, and sound including OPL. Measure actual limits on the Sunton and bring unmet requirements to Greg rather than waiving them or assuming another board solves them. Other Kyra games and EOB3/AESOP are separate future scope; their priority is maintained in issue #22, not here.

Keep user game data out of source, firmware, and CI. Greg supplies his own DOS data on microSD. ScummVM's `kyra.dat` is engine data and may be bundled. Preserve GPLv3-or-later notices and source obligations. Do not contact upstream trackers or forums; note potentially useful upstream work in [`docs/decisions.md`](docs/decisions.md) for Greg to decide and handle.

## Existing implementation context

The product baseline is pinned in [`config/toolchain.lock.json`](config/toolchain.lock.json): ScummVM `v2026.4.0` and ESP-IDF 6.1.1 with the bundled compiler. The maintained app builds only Kyra's EOB subengine, uses small reviewable ScummVM patches, and includes a host/device serial protocol for screenshots and injected touch, key, and text input. See [`docs/build.md`](docs/build.md) for reproducible build instructions and the evidence/limits for each image; see [`docs/serial-protocol.md`](docs/serial-protocol.md) for the wire format.

The Sunton is an ESP32-S3 with a parallel RGB panel, GT911 touch, SPI microSD, and octal PSRAM. A speaker is attached, but the audio hardware, wiring, and output have not been verified on Greg's board. Runtime checks confirmed the board marking, 16 MB flash, 8 MiB PSRAM, and GT911; the module suffix and `TF1 V1.2` marking are not identified. Do not infer unverified board capabilities from reference designs. The panel scans framebuffer memory continuously, so preserve the RGB driver's buffer ownership and measure stability on the physical panel rather than inferring it from a successful framebuffer capture.

The historical port survey in [`BRIEF.md`](BRIEF.md) is context, not a required baseline. Official ports can inform backend design but are not automatically compatible with the pinned ScummVM and IDF versions. Prefer current pinned dependencies and fix evidenced integration failures one at a time.

## Reproducible development environment

Builds and non-USB tests run in the pinned Espressif IDF SBX image. `docs/build.md` documents the isolated sandbox setup, required blank credential-forwarding variables, source-tree and image manifests, host-only flashing/capture, and SBX-side decoding/tests. In each sandbox command, source the image's `$IDF_PATH/export.sh`; keep dependency clones and build trees in SBX. Git operations on the project worktree stay on the host because its external Git metadata is not mounted inside SBX. Do not widen network policy or expose USB over RFC2217 without Greg's approval.

## Development and device loop

1. Build, run tests, and decode captures in the pinned SBX image. Keep the project worktree mounted at the same path; keep throwaway dependency clones and build trees in SBX.
2. Record the source revision, toolchain tag/digest, merged-image SHA-256, flash offsets, and relevant test setup with each device run. The build manifest records source identity, patch hashes, toolchain, offsets, image size, and hash.
3. Use host-side tools only for serial-port identification, flashing, raw UART capture, and protocol I/O. Confirm the board and image before writing. Greg authorized full-layout writes on his identified dedicated Sunton development board; that does not authorize formatting/deleting SD contents or game files.
4. Treat an input ACK as queue acceptance only. Verify consumption with the device input log or a resulting framebuffer capture. Treat a framebuffer capture as software output, not proof of physical panel stability.
5. On each hardware test, keep logs and screenshots outside tracked source unless a reviewed image is useful to the README. Preserve exact image identity and report what was observed, how long it was observed, and what remains unverified. Greg owns interactive playtests.

## Maintained Sunton and optional P4 boundary

Maintain the Sunton's board configuration, RGB/bounce-buffer path, GT911 polling/reset sequence, SD/audio drivers, build coverage, and focused tests. Keep board-specific hardware drivers separate from portable backend behavior. Extract shared interfaces only where a second implementation or measured need justifies them; do not build a broad abstraction speculatively.

If Greg later chooses a P4, add its DSI, GT911, SDIO, audio, memory, and PPA drivers and tests without removing Sunton support. Do not assume PPA scaling is pixel-exact, performance is equivalent, or a P4 is required to meet the product goals. Verify board SKU and chip revision before any P4 build/flash.

## Testing and verification

- **Without hardware:** run the containerized IDF build; protocol framing, screenshot decoding/conversion, and captured-artifact tests; and focused SDL/headless tests for palette conversion, integer scaling, layout bounds, coordinate transforms, and input mapping. Keep fixtures free of proprietary game data.
- **On hardware:** test Sunton display patterns and full screenshots; physical and injected touch/key/text; read-only SD detection; audio/OPL quality and CPU load; display timing/flicker/bandwidth; app/partition sizing; save/load across a physical power cycle; and update/recovery behavior. Test another board only if it is added as an explicit target.
- **Evidence discipline:** distinguish static ELF size from runtime internal heap and PSRAM; distinguish synthetic input from physical interaction; distinguish framebuffer contents from panel behavior; and distinguish a boot/scene from full-game verification. Record the exact image hash and source revision. Mark behavior unverified when direct evidence is absent.
- **Data and license:** never include user game files in the repository, firmware, build inputs, or CI. Preserve GPLv3-or-later notices and make corresponding source available for any distributed firmware.

## Principal risks

| Risk | Engineering response |
|---|---|
| S3 internal RAM, PSRAM bandwidth, or CPU load limits gameplay or OPL. | Measure runtime heap, frame stability, and audio load on the Sunton; keep the board supported and present measured tradeoffs to Greg. |
| RGB panel contention causes flicker, drift, or tearing. | Preserve framebuffer ownership and recovery behavior; correlate physical observations with logs and workload. Do not treat successful initialization or a screenshot as panel proof. |
| Small touch targets or zoom hide required UI. | Measure usability on the confirmed 5-inch screen; retain full-screen integer scaling as a recoverable fallback. |
| Text entry or save/load behavior differs from injected-input smoke tests. | Verify actual game consumption, physical keyboard behavior, and save restoration; ACK alone is not proof of application behavior. |
| P4 board revision, toolchain, or PPA behavior differs from assumptions. | Keep P4 optional; confirm SKU/revision and test pixel fidelity before relying on its hardware path. |
| Game edition/language differs from the tested copy. | Record the exact DOS edition/language used for detection and playtesting without copying user game data. |
| Scope expands or a requirement is silently waived. | Use issue #22 for priority, one issue per change, and the decision log for product choices; ask Greg before changing target or requirements. |
