# ESP of the Beholder: Development Plan

**Status:** Initial plan for Greg's review. Project/firmware code remains gated on approval of this plan. Effort bands are engineer-days for one developer, excluding hardware shipping, Greg's playtest time, and waits for decisions.

## Goal and sequencing

The first outcome is Eye of the Beholder 1 running on Greg's existing Sunton ESP32-8048S050, with enough touch interaction to test dungeon movement and combat on a 5-inch screen. This is a deliberately bounded spike, not the final product architecture. Only after that playtest should the project commit to the Waveshare P4 handheld.

The product sequence is EOB1/2 on the Waveshare P4 5-inch; handheld essentials; the remaining Kyra games; the Waveshare P4 7-inch; and, last, a separate EOB3/AESOP feasibility decision. Keep game data out of source, firmware, and CI. Greg supplies his own DOS data on microSD.

## M0 findings and proposed starting point

The public sources are useful references, but none is an unmodified, current-ScummVM baseline that built cleanly in this experiment:

| Candidate | Observed source/toolchain | Experiment result and implication |
|---|---|---|
| [scummvm-tdeck](https://github.com/varna9000/scummvm-tdeck) | Default branch HEAD `4e587780` (2026-04-11); ScummVM reports `2.9.0git`; its backend README says ESP-IDF 5.3 or newer. | A Kyra/EOB-only ESP32-S3 app built with IDF 5.5.5 after throwaway adjustments to the port: set the engine/subengine to `kyra`/`eob`, remove quotes around IDF response-file arguments, re-enable RTTI after IDF's `-fno-rtti`, and add the generated libpng config include path. The T-Deck Monkey Island demo was excluded from the build. App image: **5,770,672 bytes** (`0x580db0`); app partition: `0xb00000`, with `0x57f250` free. Static IDF size report: DIRAM 143,367/341,760 bytes (198,393 remain); IRAM 16,384/16,384 bytes (no reported remainder); flash code 4,361,024 bytes and flash data 1,311,328 bytes. This is static link-time accounting, not runtime free heap or PSRAM headroom. It is the strongest S3 spike reference, but not a drop-in build or proof of Sunton performance. |
| [Espressif ESP32 ScummVM port](https://github.com/espressif/esp32-scummvm/tree/esp32p4-ev) | `esp32p4-ev` HEAD `52b4c6f5` (2024-12-09); ScummVM reports `2.9.0git`; README describes ESP-IDF master and says 5.3.x may work. | With IDF 5.5.5, the P4 bootloader exceeded the configured partition-table gap: `0x60c0` bytes versus a `0x6000` maximum, before the app was compiled. No app-size or RAM result. Treat this branch as a code reference; its partition/build setup needs reconciliation before adoption. |
| [tab5adv](https://github.com/fiedoruk/tab5adv) | Wrapper HEAD `7629a2c5` (2026-09-23). Its matched firmware archive pins Espressif source commit `52b4c6f5`, reports ScummVM `2.9.0git`, and documents ESP-IDF 5.5.5 with RISC-V GCC 14.2.0+20260121. | The archive checksum matched its published `SHA256SUMS`. The documented P4 build reached app compilation but stopped on `tab5-crt.h:29` with `-Werror=misleading-indentation`; no firmware size was produced. It is a useful P4/touch reference, but the verified source is still on the same older ScummVM base and is not yet a reproducible build in this sandbox. |

The brief's ScummVM `v2026.4.0` reports version `2026.4.0`, so these port sources' `2.9.0git` baseline is materially behind the desired current release. **Recommendation:** use T-Deck code only as a time-boxed Sunton reference; use tab5adv and Espressif as P4 references. Prefer `v2026.4.0` for the maintained product baseline, porting only the backend pieces needed. If that blocks the first dungeon, permit a short-lived 2.9.0git spike, but decide the migration path before shared-backend/product work. No candidate-base choice is considered final until M1 records the chosen source commit and M3 proves it boots EOB1.

### Reproducible development environment

Use the tested SBX OCI template `docker.io/espressif/idf:v5.5.5`; its ARM64 image digest is `sha256:0a952afa7b3fce016bc894a1b0cde98efb6027c4c95dd2fa6a94f6d7fee93e17`. The `v5.5.5` tag exists and matches tab5adv's documented toolchain; `release-v5.5.5` does not exist. Create the local sandbox with the approved no-credentials/no-static-MCP pattern and the worktree bind mount. Source `$IDF_PATH/export.sh` in each `sbx exec` command; the image sets `IDF_PATH=/opt/esp/idf`, and the tested IDF Python environment is `/opt/esp/python_env/idf5.5_py3.12_env`. `idf.py` is not on PATH until export is sourced.

The shell-only SBX image was not sufficient as a build image (Debian 13/Python 3.14, no IDF). The Espressif image worked on ARM64. Network access to the public source/archive endpoints and available disk were sufficient in this run; no policy change was requested. Keep Git commits and pushes on the host. A worktree bind mount does not expose its external Git worktree metadata inside the container, so don't depend on in-container Git commands for the mounted project. Keep throwaway upstream clones/build trees inside the sandbox, not in this repository. Leave network policy unchanged; if a future download is blocked, inspect `sbx policy log esp-beholder-build` and ask before any widening.

## Milestones

| Milestone | Scope, dependencies, and exit criteria | Effort |
|---|---|---:|
| **M0 — Plan and feasibility (complete)** | Read the brief, create this plan and `docs/decisions.md`, and run bounded candidate/toolchain experiments. **Exit:** Greg approves the roadmap before project code starts. | 2–4 days |
| **M1 — SBX build and host-loop tooling** | Pin the SBX IDF image/tag/digest and ScummVM source revision; build a minimal reproducible artifact in SBX. Implement host-only flash/serial-log tooling, merged firmware image production, and a documented device protocol: framed messages with version, opcode, length, sequence/ack, and integrity check; commands for screenshot request and touch/key/text injection. M1 specifies the protocol and scripts, but does **not** claim end-to-end screen/input verification before the drivers exist. **Exit:** a clean SBX build produces one merged image, and host tooling is ready to flash/capture without forwarding USB or credentials into SBX. Depends on plan approval and Greg's preferred/approved flash workflow. | 2–4 days |
| **M2 — Sunton hardware bring-up** | Verify actual board/module, RGB timing and pin map; bring up an RGB test pattern with bounce buffers, polled GT911, and SD. Exercise the M1 protocol end-to-end: serial screen dump becomes a viewable image, and injected taps/keys/text produce acknowledged device input. Poll touch because GT911 INT and audio LRCLK share GPIO 18; reset the touch controller before enabling audio. **Exit:** stable display/touch/SD smoke test, repeatable screen captures and input injection, and host logs. No game or audio required. Requires Greg to connect the board; ask before erasing flash or changing its partition layout. | 3–6 days |
| **M3 — ScummVM/Kyra boot and EOB1 intro** | Build the chosen source revision with Kyra, start ScummVM on Sunton, and detect Greg's DOS EOB1 files from SD. Use the existing backend as a reference, keeping engine changes minimal and visible. **Exit:** EOB1 intro is visible and the app can be restarted with useful logs. Game files stay out of the repo, image, and CI. | 3–7 days |
| **M4 — Reach the dungeon** | Get through character creation with injected serial text or a save created in desktop ScummVM using the matching source version. Add only essential controls to walk and fight; defer OPL/audio if S3 CPU or bring-up makes it a risk. **Exit:** Greg is in the dungeon and can walk and fight on the Sunton. This is the first functional checkpoint; do not wait for architectural cleanup or polish. | 2–5 days |
| **M5 — Touch spike and P4 purchase gate** | Try the 800×480 Sunton at integer 2× scaling; test movement, turning, tap/drag inventory, target size, cursor visibility, legibility, and a minimal control layout with Greg. Record comfort issues and compare direct touch with an offset cursor. **Exit:** Greg decides whether touch and the 5-inch size justify buying the P4 5-inch board; stop or revise scope if not. | 3–6 days plus Greg's playtests |
| **M6 — Shared backend and SDL headless tests** | Start only after M5 is a go; this work must not delay M3/M4. Extract reusable input, game-surface conversion, integer scaling/layout, and platform interfaces behind a small hardware layer. Add SDL/headless tests for rendering, input mapping, and layout. Avoid abstracting board-specific drivers without evidence. **Exit:** shared logic passes automated tests and Sunton/P4-specific drivers remain separate. Can overlap M7 after the M5 decision. | 5–10 days |
| **M7 — Waveshare P4 bring-up** | After the board is acquired, confirm SKU and chip revision; pin a compatible IDF configuration. Bring up display/DSI, GT911, SDIO, audio path, buttons, and power measurements that the board actually exposes. Measure whether PPA scaling is nearest-neighbor and pixel-exact; otherwise use CPU scaling and retain PPA only for operations it proves correct. **Exit:** hardware smoke tests and a ScummVM screen run reliably, with memory/bandwidth observations on the device. Requires Greg to provide board details and approve any destructive flash/layout operation. | 5–10 days |
| **M8 — EOB1/2 fully playable on P4** | Complete touch controls, game text, inventory drag/drop, save/load, and representative playthrough checks for both games. Start from full-screen integer scaling as the safe fallback. Evaluate (do not assume) a zoom layout, an engine view hint versus heuristic, and an SD override format; every unknown screen must retain a recoverable full-screen mode. Evaluate automatic text keyboard at `GUI_EoB::getTextInput` as a candidate hook; serial text injection remains the early path. **Exit:** Greg can play both games, enter text, and save/load through real-device testing. | 10–20 days |
| **M9 — Handheld polish** | Implement agreed settings, volume/brightness, crash logs, suspend/light sleep, autosave, boot-to-last-game, and SD firmware updates. Add battery status only if the selected board exposes a reliable measurement. **Exit:** agreed polish checklist, including update/recovery and save-preservation checks, passes. | 5–15 days |
| **M10 — Other Kyra games** | After M9, enable and smoke-test Legend of Kyrandia 1–3 and Lands of Lore with user-provided files. Add other engines only if their cost is demonstrably small and Greg agrees. **Exit:** report per-game detection, boot, input, audio, and save/load status; do not infer full completion from reaching a scene. | 5–10 days |
| **M11 — Waveshare 7-inch support** | After M9 (and after M10 in the proposed priority order), add the 7-inch panel and GT9271 touch variant. Reuse 1280×720 layouts and size controls in millimetres, then validate actual touch/display behavior. **Exit:** same firmware supports both boards with correct panel, touch, and usable control sizes. | 5–10 days |
| **M12 — EOB3 feasibility** | Last, reassess ThirdEye/AESOP maturity, EOB3 boot/gameplay/save gaps, memory, and integration cost. Treat it as a separate engine, not a Kyra milestone. **Exit:** bounded go/no-go and estimate for Greg, not an assumed implementation commitment. | 3–8 days |

## Development and device loop

1. Run builds, tests, and firmware tooling in the pinned SBX image using `sbx exec -w "$PWD" esp-beholder-build bash -lc '…'`. Keep dependency/source clones and build directories in the sandbox. Git commit/push stays on the host. Do not mount credentials or forward GitHub/MCP access.
2. Produce a single merged image (bootloader, partition table, app, and any permitted engine data) in the shared worktree. Include no game data. Record the source revision, IDF tag/digest, image hash, and flash offsets with every test artifact.
3. Use a host-side script for USB work. It should select/confirm the serial device and image, flash with host-installed `esptool`, and capture serial logs to an ignored/shared output folder. Do not make the container open the USB device. Use app-only flashing during iteration when it preserves saves; ask Greg before erase/full-layout changes.
4. Define the serial capture/input protocol in M1; implement and prove it with Sunton drivers in M2. Separate machine-readable framed commands/responses from human-readable logs. Use a bounded screenshot format and sequence/acknowledgment so incomplete transfers are detectable; choose raw/RLE/compressed pixels only after measuring transfer time and device cost. Support screenshot capture, tap/drag, key, and text injection; save captures with timestamps and build identity.
5. On each hardware checkpoint: build in SBX, flash/capture on host, archive the device log and image, then use automated host-side decoders/tests. Greg owns interactive playtests and reports what feels usable.

## Carry-forward and throwaway boundary

Carry forward from the S3 spike only verified ScummVM backend logic, key/action mappings, palette conversion and dirty-rectangle behavior, input protocol, layout data that works at physical target sizes, test fixtures that contain no game files, and the host flash/log tooling. Keep all engine edits small and labelled; prefer backend-side solutions.

Expect to replace Sunton/T-Deck pin initialization, GT911/audio sharing details, RGB panel and bounce-buffer configuration, S3-specific pixel-copy optimizations, and any one-off build shims. The P4 has a different SoC, DSI panel, SDIO, audio components, memory system, and PPA. The same 320×200 integer-scaled game image is physically close in size at Sunton 2× and P4 5-inch 3×, making the playtest useful, but it does not make the drivers interchangeable. Keep the S3 spike tightly scoped; do not let its limitations dictate the P4 architecture.

## Testing and verification

- **Without hardware:** containerized IDF configuration/build; host-side protocol framing and screenshot conversion tests; SDL/headless tests for palette conversion, integer scaling, layout bounds, coordinate transforms, and input mapping; ScummVM testbed where its heavy dependencies permit; save/config/filesystem/audio interface tests without proprietary data.
- **On hardware:** test patterns and full screenshots; touch polling/drag/keyboard; SD detection and user data discovery; sound and CPU load; display timing/flicker/bandwidth; app/partition sizing; repeated boot/save/load; suspend/resume and firmware update/recovery.
- **Evidence discipline:** record measured static ELF size and section use separately from runtime free internal heap/PSRAM. The M0 S3 size result has no runtime PSRAM/headroom measurement. Test PPA pixel fidelity with a known grid/checkerboard before relying on it. Do not treat successful compilation or a first playable scene as full-game verification.
- **Data and license:** no user game files in the repository, firmware, or CI; `kyra.dat` is ScummVM engine data and may be bundled. Keep GPLv3-or-later notices/source obligations. No upstream issues, pull requests, forum posts, or other contact; list possible upstream-worthy fixes in `docs/decisions.md` for Greg to handle himself.

## Risks and early retirement

| Risk | Retire it early |
|---|---|
| Port sources are on ScummVM `2.9.0git`, well behind `v2026.4.0`. | M1 pins the spike source; M3 proves the first scene; before M6 decide the maintained base and quantify the port/rebase delta. |
| Existing candidate builds need local workarounds or config changes. | Keep experiments throwaway; first M1 build on the selected source is a gate, and preserve the exact errors/flags in the build notes. |
| S3 internal RAM and RGB panel bandwidth compete with ScummVM. | Use the small Kyra-only build; measure section use; bring up bounce-buffer test pattern before game; measure runtime heap/PSRAM on the physical board. |
| Touch is fiddly or UI is hidden by zooming. | M5 uses real playtests before P4 purchase; full-screen is fallback; defer zoom and make it user-switchable. |
| P4 revision/IDF mismatch or PPA scaling changes pixels. | Confirm chip revision before M7; pin/test the matching IDF; use a pixel grid and CPU fallback. |
| Text entry blocks character creation or save names. | Use injected text/save for M4; later test a manual keyboard and a `GUI_EoB::getTextInput` hook. |
| Audio, battery, suspend, or enclosure expands scope. | Defer audio if needed on S3; battery only after hardware sensing is verified; enclosure is separate; polish follows playable core. |
| Game edition/language differs from tests. | Ask Greg which DOS editions/languages he owns before detector and playtest coverage is finalized. |
| Upstream licensing/contact requirements are violated. | Keep GPL notices, do not distribute game data, and never contact upstream trackers/forums on Greg's behalf. |

## What Greg needs to do, and when

- **Before M1:** approve this plan; choose the host flash/log approach (recommend the host script). RFC2217 remains off unless Greg explicitly approves the sandbox serial exposure and its narrowly bound network setup.
- **M2:** connect the Sunton and confirm the actual module/pin assumptions. Approve before erase or partition changes.
- **Before M3/M4:** provide his own DOS EOB1 data on SD and identify edition/language; alternatively create a party save with a matching desktop ScummVM build. Do not upload game files to the repo or CI.
- **M4/M5:** try the first dungeon, inventory, and controls and decide whether the Sunton 5-inch experience supports proceeding to the P4 purchase.
- **Before M7:** provide the Waveshare board SKU/chip revision and confirm any required destructive flash action.
- **M8/M9:** provide EOB2 data and playtests; decide whether firmware binaries will be public and which polish features are in scope.
- **M10/M11:** provide data for any additional games and decide whether/when to acquire the 7-inch board.
- **Before battery UI or enclosure work:** identify battery only when ready; enclosure remains a separate project unless Greg changes scope.

## Decisions requiring Greg

See [`docs/decisions.md`](docs/decisions.md) for the dated log, recommendations, status, and exact open questions. Key choices are game editions/languages, host flashing workflow, left/right default movement pad, firmware binary distribution/source release, enclosure scope, battery selection, and product ScummVM baseline. Recommendations are provisional; hardware-target, license, large-dependency, and destructive-device changes require Greg's approval.
