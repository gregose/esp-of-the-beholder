# ESP of the Beholder: Project Brief

This brief is for the coding agent that will build ESP of the Beholder. It covers what Greg wants, the hard constraints, the hardware, what already exists to build on, and design ideas worth considering. **It is not a step-by-step plan.** The current roadmap is in `PLAN.md`; maintain it as implementation evidence and decisions evolve.

## 1. What Greg wants

**Right now:** play **Eye of the Beholder 1** on his existing **Sunton ESP32-8048S050** (ESP32-S3, 5" 800×480 touchscreen) **as soon as possible**. Reach the dungeon quickly by staging features, not by taking shortcuts that create technical debt. The Sunton is a maintained target and may be the final hardware; test whether EOB is comfortable by touch and whether its screen is big enough.

**Then:** a purpose-built touchscreen handheld, in priority order:
1. Eye of the Beholder 1 and 2 (DOS), fully playable with comfortable touch controls and working sound/OPL on the maintained Sunton target.
2. Handheld polish on Sunton: settings, volume, brightness, battery indicator where supported, suspend, autosave, crash logs, easy firmware updates.
3. The other games ScummVM's Kyra engine runs: Legend of Kyrandia 1–3 and Lands of Lore. Other ScummVM engines are welcome if they cost little.
4. Optionally add support for the Waveshare ESP32-P4 5" and 7" boards while preserving Sunton support.
5. Eye of the Beholder 3, which needs a different engine (AESOP; see §5.6), remains last.

**Not wanted for now:** non-DOS game versions, MT-32 or General MIDI music, Wi-Fi features, shipping any game data.

## 2. Development plan

The initial **`PLAN.md`** was completed during M0. Greg authorized beginning M1 after this documentation revision; future sessions should follow and update the roadmap without another plan-approval wait.

- **The fastest path to EOB1 on the Sunton is the first phase.** Greg wants to be in the dungeon, walking and fighting, as early as possible. Plan short checkpoints he can try along the way, while maintaining the Sunton drivers/build coverage and focused tests from the first increments.
- **Make it realistic.** Quick research and throwaway experiments during planning are fine and encouraged (for example, check whether the candidate base ports build in your container).
- **The plan should cover, at minimum:**
  - phases and milestones, each with exit criteria and rough effort;
  - the development loop across the container and the host (§3.1), including how you'll see logs and the screen;
  - which existing code you'll start from and why (§5);
  - how maintained Sunton support carries forward if a Waveshare P4 is added; do not treat Sunton drivers or project code as throwaway;
  - testing and verification, including what can be tested without hardware;
  - risks and how you'll retire the biggest ones early;
  - what Greg needs to do, and when (hardware, game files, flashing, playtests, decisions);
  - decisions you need from Greg, with your recommendation for each.

Keep `docs/decisions.md` current as work proceeds.

## 3. Constraints

These are requirements. Ask Greg before departing from any of them.

### 3.1 Development environment

- **All development happens in a container:** an SBX sandbox or a Docker container. Builds, tests and tooling run there.
- **USB flashing and debugging happen on the host.** The container can't see the board. (On macOS, containers can't reach USB serial devices at all.) Design a smooth loop across this boundary. Options to evaluate:
  - **Greg runs a host script** that flashes the latest build and captures serial output into a folder shared with the container. Minimal host tooling (Python with `esptool`).
  - **An RFC2217 serial bridge:** esptool ships `esp_rfc2217_server.py`, which exposes a serial port over TCP. Inside the container, `esptool` and `idf.py flash monitor` accept `rfc2217://host:port` URLs, so you could flash and monitor yourself. This opens the board's serial port to the sandbox, so it needs Greg's approval and a narrow binding. The sandbox's network policy may also need to allow it.
  - **A browser flasher** (ESP Web Tools or esptool-js) for flashing with no host tooling, plus a separate way to capture logs.
- Build outputs should include a single merged image (for example from `esptool merge_bin`) that's easy to flash from the host.
- Whatever the loop is, you need a way to **see the device's screen without photos** (for example a serial command that dumps the game screen as an image) and to **inject input** (taps, keys, text) for scripted tests.
- Pin the ESP-IDF version (for example via the `espressif/idf` image) and record it.

### 3.2 Project rules

- **License:** GPLv3-or-later, matching ScummVM, Espressif's port and ThirdEye.
- **Reuse proven code** wherever possible, especially ScummVM, existing ESP32 ScummVM ports, and ESP-IDF and Espressif components. Don't reimplement what exists.
- **No game data** in the repo, the firmware or CI. Greg supplies his own game files on the SD card. ScummVM's `kyra.dat` is engine data, not game data, and may be bundled.
- **No upstream contributions.** ScummVM's `AI-GUIDELINES.md` forbids AI-authored code and requires human-written PRs and commits. Never open issues or PRs, or post, on the trackers or forums of ScummVM, Espressif's port, tab5adv, scummvm-tdeck or ThirdEye. Note anything worth upstreaming in `docs/decisions.md`; Greg decides and does it himself.
- **Keep engine changes minimal and visible.** Prefer backend-side solutions. Any change to ScummVM's engine code should be easy to find and explain.
- **Never** ask for or use Greg's personal browser sessions or credentials; use public sources, or ask him to paste content.
- **Playtests are Greg's.** Greg has authorized flash erasure and partition/layout writes on the identified dedicated Sunton development board without repeated approval. Ask before destructive writes to other devices. This does not authorize formatting or deleting an SD card or game files.
- **Ask Greg before** changing the hardware targets, the license, or adding large dependencies.

## 4. Hardware

### 4.1 Sunton ESP32-8048S050 (maintained target candidate; Greg owns one)

From Tom's CYD-GoldBoxGameEngine board file `src/boards/esp32s3_50_rgb.hpp` (MIT), which notes its pins match LovyanGFX's Sunton 8048S050 setup. It was written for a near-identical Freenove/Hosyond board, so confirm on Greg's unit, especially audio and flash size.

| Item | Detail |
|---|---|
| SoC | ESP32-S3, dual-core Xtensa at 240 MHz, 512 KB internal SRAM. Module believed to be N16R8 (16 MB flash, 8 MB octal PSRAM). |
| Display | 5" IPS 800×480, 16-bit parallel RGB with no controller. DE 40, VSYNC 41, HSYNC 39, PCLK 42. R0–R4 = 45 48 47 21 14; G0–G5 = 5 6 7 15 16 4; B0–B4 = 8 3 46 9 1. 13 MHz pixel clock; HSYNC and VSYNC polarity 0, front porch 4, pulse 4, back porch 8; data out on the falling clock edge. Backlight GPIO 2 (high = on). About 0.135 mm per pixel. |
| Touch | GT911 on I²C, SDA 19, SCL 20, RST 38. The S050C reference says INT connects to GPIO18 only if R17 is bridged; the user's board photos show R17 unpopulated. GPIO18 is also the amplifier's LRCLK. Poll touch, do not assume GPIO18 controls the address, and establish reset/address behavior before starting audio. |
| SD | SPI on its own bus: CS 10, SCLK 12, MISO 13, MOSI 11 |
| Audio | NS4168 I²S amplifier (no codec, no enable pin), BCLK 0, LRCLK 18, DATA 17, speaker socket. GPIO 0 is also the BOOT button. |
| Known concern | The RGB panel constantly reads its framebuffer from PSRAM, competing with the game for bandwidth. ESP-IDF's RGB panel driver supports bounce buffers in internal RAM, which usually fixes flicker and drift. |

### 4.2 Waveshare ESP32-P4-WIFI6-Touch-LCD-5 (optional additional target)

From Waveshare's product page and docs.

| Item | Detail |
|---|---|
| SoC | ESP32-P4 (ESP32-P4NRW32X), dual-core RISC-V (up to 360 MHz per Waveshare's P4 docs), 768 KB HP L2 memory |
| Memory | 32 MB PSRAM (in-package), 32 MB flash |
| Display | 5" IPS, **720×1280 portrait panel**, HX8394, MIPI-DSI 2-lane; used in landscape at 1280×720. Optically bonded 6H toughened flat glass. About 0.0865 mm per pixel. |
| Touch | GT911, 5-point |
| Audio | ES8311 codec, ES7210 echo canceller, two microphones; GH1.25 speaker header, 8 Ω 2 W speaker included |
| Storage | microSD over SDIO 3.0 (4-bit) |
| USB | Type-C USB-to-UART (power, flashing, debug), Type-C USB 2.0 OTG high-speed |
| Power | MX1.25 3.7 V Li-ion header with charging; RTC battery header; POWER button (short press on, 2 s press off), BOOT, RESET |
| Other | ESP32-C6 Wi-Fi co-processor (unused), MIPI-CSI, 40-pin header. SKUs 33762 (standard), 33763 (-C with camera). $44.99–52.99. |

**To confirm:** the chip revision (recent ESP-IDF releases make you choose between support for revision ≥3.0 and <3.0, and an image built for the wrong one won't boot), all pins, DSI timings, the amplifier enable pin, whether firmware can read the POWER and BOOT buttons, and whether battery voltage can be measured.

### 4.3 Waveshare ESP32-P4-WIFI6-Touch-LCD-7 (optional future target)

Same SoC, memory, audio family and 720×1280 resolution. ILI9881C panel, GT9271 10-point touch, metal case, flat glass, about 0.121 mm per pixel. With identical pixels, the same layouts work; controls are just physically larger.

## 5. What exists to build on

### 5.1 ScummVM and its Kyra engine

- **Latest stable release:** `v2026.4.0` (verified 2026-11-17). ScummVM now uses calendar versioning. This release adds an optional automap overlay for EOB 1 and 2.
- **The Kyra engine** runs EOB 1 and 2, Legend of Kyrandia 1–3 and Lands of Lore. In `configure` it's `kyra`, with subengines `eob` and `lol`.
- **Engine data:** it needs `kyra.dat` (in `dists/engine-data/`), tables extracted from the original executables.
- **Screen:** EOB's DOS versions render a 320×200 8-bit paletted screen through `copyRectToScreen`. The 3D view is source rectangle (0,0,176,120); the party panel is (176,0,144,168).
- **Keymap:** EOB already has a ScummVM keymap (`engines/kyra/engine/eobcommon.cpp`), so on-screen buttons can simply send keys:

| Action | ID | Default key |
|---|---|---|
| Forward / Back | MVF / MVB | Up / Down |
| Strafe left / right | MVL / MVR | Left / Right |
| Turn left / right | TL / TR | Home / PageUp |
| Automap | AMAP | Tab |
| Inventory | INV | i |
| Inventory ↔ character sheet | SCE | p |
| Camp | CMP | c |
| Cast spell | CSP | Space |
| Spell level 1–6 | SL1–SL6 | 1–6 |

- **Text input:** Kyrandia signals text input through `kFeatureVirtualKeyboard` (`gui_v2.cpp`, `gui_lok.cpp`). EOB doesn't. Its text entry goes through `GUI_EoB::getTextInput`, which is a natural one-line hook if an auto-appearing keyboard is wanted.
- **Saving:** Kyra supports an autosave slot, which is useful for a handheld.
- **Backend testing:** ScummVM's `testbed` engine exists to exercise a new backend (graphics, events, filesystem, save files, audio). It pulls in many heavy components.
- **Small-device backends** worth reading: `null`, `ds`, `psp`, `n64`, `3ds`, `dc`.

### 5.2 Espressif's ScummVM port: `espressif/esp32-scummvm`

- Branch `esp32p4-ev`, last updated December 2024, against ScummVM `2.9.0git`; this is historical backend reference, not the product version baseline.
- Targets Espressif's ESP32-P4-Function-EV board (1024×600 MIPI-DSI), using the `esp32_p4_function_ev_board_noglib` BSP. It was built with ESP-IDF master of that time; its README says 5.3 may work.
- The backend is in `backends/platform/esp32` and is about 1,400 lines: graphics through the PPA, mixer, FreeRTOS mutexes, a POSIX filesystem, SD with a block cache, and USB HID keyboards.
- **Build:** an ESP-IDF component runs ScummVM's own `configure --host=esp32` and `make libs` as an `ExternalProject`, then links the resulting libraries with `WHOLE_ARCHIVE`. Engines are listed in a CMake variable. `make esp32dist` builds the SD-card support folder. The binary is over 10 MB with about 10 engines.
- **Limitations:**
  - It stretches the game screen with one fractional PPA scale, so pixels come out uneven, and it doesn't rotate.
  - A two-finger tap opens ScummVM's virtual keyboard.
  - Its own known issues: the on-screen keyboard can't enter save names, hovering isn't possible by touch, and there's no volume control.

### 5.3 scummvm-tdeck: `varna9000/scummvm-tdeck`

- ScummVM on the LilyGo T-Deck: ESP32-S3, 16 MB flash, 8 MB octal PSRAM, 320×240 ST7789 SPI display, MAX98357A I²S amplifier, microSD.
- Derived from Espressif's port. Builds with ESP-IDF ≥5.3. GPL-3.0.
- Engines enabled: SCUMM (including HE), AGI, SKY, Queen, DreamWeb. Described as "borderline" for SCUMM v6+ games.
- A useful reference for an ESP32-S3 port, but its `2.9.0git` baseline is not the product source pin. M0's Kyra-only experiment produced static image/section measurements, not runtime proof that EOB1/2 and polish fit on Sunton. Start from the latest stable ScummVM and investigate specific integration failures rather than inheriting this port's version.

### 5.4 tab5adv: `fiedoruk/tab5adv`

- ScummVM adventures on the M5Stack Tab5: an ESP32-P4 with a 5" 1280×720 screen, the same chip and resolution as the Waveshare 5". Built on Espressif's port. GPL-3.0-or-later.
- **Touch scheme:**
  - left- and right-click buttons;
  - a pointer mode that moves the cursor without clicking (for hover);
  - a keyboard;
  - a quick panel with volume, rotation lock and an experimental CRT filter.
- Status: a preview (0.3.0-rc3); 13 games reach their first playable scene. The M0-matched archive used ScummVM `2.9.0git` and ESP-IDF 5.5.5; use it as an optional P4/touch reference, not the product version baseline.

### 5.5 Tom's CYD-GoldBoxGameEngine: `tomtombombadil/CYD-GoldBoxGameEngine`

- MIT. Not ScummVM-based, but it already drives the Sunton's display, touch, SD and audio (§4.1).
- Its `copy_doubled` routine shows 2× pixel doubling into the RGB panel's framebuffer.
- Its project tooling (web flasher, crash decoding, host builds) is worth a look.

### 5.6 Eye of the Beholder 3

- **ThirdEye** (`psi29a/thirdeye`, GPLv3): an open-source reimplementation of John Miles's AESOP engine. When last checked it booted EOB3 from the original data, rendered its menu, and walked a populated dungeon; combat and saving weren't confirmed.
- **Miles's own AESOP code:** he released his documentation and part of the code into the public domain.
- Re-evaluate both when EOB3 comes up. It's a separate engine from ScummVM, so it would sit alongside it.

## 6. Design ideas and recommendations

These come from research and discussion with Greg. Treat them as strong suggestions, and challenge them in your plan where you see a better way.

### 6.1 Screen sizing

| | Sunton 5" (800×480) | Waveshare 5" (1280×720) | Waveshare 7" (1280×720) |
|---|---|---|---|
| mm per pixel | 0.135 | 0.0865 | 0.121 |
| Whole-number scale for the full game screen | 2× (640×400) | 3× (960×600) | 3× (960×600) |
| One original pixel | 0.27 mm | 0.26 mm | 0.36 mm |
| Full game screen | about 86×54 mm | about 83×52 mm | about 116×73 mm |

- **The Sunton at 2× is almost physically identical to the Waveshare 5" at 3×,** which is what makes the spike a valid size test.
- **Use whole-number scaling only.** Fractional scaling makes pixel art uneven.
- **Touch targets should be at least about 9 mm.** That's about 67 px on the Sunton and 108 px on the Waveshare 5". Sizing controls in millimetres lets them carry between boards.

### 6.2 Layout ideas

- **Full-screen mode** (the safe default for every game and screen): the whole 320×200 screen at the best whole-number scale, with buttons in the side bars within thumb reach.
- **An EOB "zoom" layout for the dungeon view on 1280×720:**
  - the 3D view at 4× (704×480);
  - the party panel at 3× (432×504);
  - a 240 px band under the 3D view for a big movement pad and the message text;
  - action buttons under the party panel;
  - inventory and character screens zoomed to 4× as a modal, if their slots are too small to drag.

  On the Sunton, only a rough mock fits: the 3D view at 3× (528×360) plus the party panel at 2× (288×336) is 816 px, 16 px too wide.
- **The backend needs to know which screen the game is showing** to switch layouts safely. A tiny engine hook that hints "dungeon view" versus "full-screen screen" is one way; heuristics are another. Anything without a hint should fall back to full-screen mode, and the user should always be able to force it.
- **Layouts as data** (for example INI files, with overrides on the SD card) make tuning fast without reflashing.
- Zoom layouts, engine view hints, and INI overrides are candidate designs to assess through playtests; none is a prerequisite for the first dungeon or full-screen fallback.

### 6.3 Touch ideas

- **Tap and drag:** tap = left click, drag = drag with the button held. Drag is what EOB's inventory needs.
- **Right click:** two-finger tap, long press, or a right-click-mode button. Espressif's two-finger keyboard gesture conflicts with the two-finger option.
- **Cursor while dragging:** draw the cursor, and any item attached to it, offset from the finger (about 8 mm), and drop at the drawn position, so the finger doesn't hide what's being placed. Compare it against plain direct touch in a playtest.
- **On-screen keyboard:** one that appears automatically when the game wants text (§5.1), plus a manual Keyboard button.
- **Pointer mode** (tab5adv's idea) for anything that needs hover.

### 6.4 Display pipeline ideas

- **ESP32-P4:** keep the 320×200 game screen in internal RAM, convert dirty regions through a palette lookup table, and use the PPA to scale by whole numbers and rotate 90° into double-buffered RGB565 framebuffers in PSRAM. **Verify early that the PPA scales nearest-neighbour** (pixel-exact). If it doesn't, scale on the CPU and use the PPA only for rotation.
- **ESP32-S3 (Sunton):** CPU pixel doubling with a palette lookup table, dirty rectangles, and bounce buffers in internal RAM for the RGB panel.

### 6.5 Architecture ideas

- Maintain the Sunton board backend and focused tests from the first increments. After playtests justify it, extract shared backend logic over a small hardware layer; add a P4 and desktop SDL build as optional targets without making either a prerequisite for the first dungeon.
- **A ScummVM fork with the backend in-tree** is how Espressif's port is structured, and probably the least friction. Keep engine changes as clearly labelled, minimal commits.
- **Make the list of enabled engines a build setting,** with Kyra first.

### 6.6 Getting to the dungeon fast on the Sunton

- **Character creation needs typed names** before an on-screen keyboard exists. Two shortcuts:
  - inject text over the serial console; or
  - Greg creates a party in desktop ScummVM (the same ScummVM version as the chosen product build), saves, copies the save file to the SD card, and loads it on the device.
- **Sound can wait** for the early dungeon checkpoint if OPL emulation is too heavy during the S3 spike. Full EOB1/2 playability still requires working sound/OPL on the maintained product target; measure actual Sunton limits and bring unmet requirements to Greg rather than silently dropping them or assuming P4 solves them.

### 6.7 Handheld polish ideas (later)

- A settings screen: brightness, volume, cursor offset, long-press time, handedness, rotation direction.
- A battery indicator, if the board can measure it.
- Suspend by light sleep. Deep sleep would lose the game state held in PSRAM.
- Autosave.
- Boot straight into the last played game.
- `kyra.dat` in a flash partition, so users copy only game files.
- Firmware updates from the SD card.

## 7. Known risks

- **The P4's PPA might not scale pixel-exactly.** There's a CPU fallback.
- **Display bandwidth:** PSRAM contention on the Sunton's RGB panel, and on the P4's DSI scan-out at 720×1280.
- **Porting effort:** bringing existing backend references up to the latest stable ScummVM and compatible ESP-IDF may be painful. Start with current stable releases, fix concrete integration issues first, and only consider an older dependency for an evidenced blocker; change one dependency at a time and record the reason and route back.
- **Memory:** internal RAM is tight on the S3 (512 KB) alongside ScummVM and display buffers.
- **CPU for sound:** OPL emulation cost, especially on the S3.
- **Touch usability:** EOB's small UI may still be fiddly by touch at 5". This is what the spike is for.
- **Hidden UI:** a zoom layout could crop away UI the game needs.
- **Chip revision versus ESP-IDF version** on the P4.
- **Treating Sunton as disposable or assuming its limitations.** Maintain its drivers/build coverage, measure runtime behavior, and explicitly decide with Greg before waiving product requirements or adding another target.
- **Optional P4 revision/toolchain mismatch.** If added, confirm the chip revision and compatible IDF before flashing.
- **ThirdEye's maturity** when EOB3 comes up.

## 8. Open questions for Greg

1. Which versions of the games does he own (GOG, floppy or CD, language)?
2. Which host flashing approach does he prefer (§3.1)? Is an RFC2217 bridge from the sandbox acceptable?
3. Handedness: should the movement pad default to the left thumb?
4. Will he publish firmware binaries? (If so, GPL source availability applies from the first release.)
5. Is the case or enclosure in scope, or a separate project?
6. Which battery is he planning?

## 9. References

- ScummVM: https://github.com/scummvm/scummvm (tag `v2026.4.0`; `engines/kyra`; `AI-GUIDELINES.md`; `dists/engine-data/kyra.dat`)
- ESP-IDF v6.1.1 release: https://github.com/espressif/esp-idf/releases/tag/v6.1.1 (latest stable as verified 2026-11-17; confirm target support and pin in M1)
- Espressif's ScummVM port: https://github.com/espressif/esp32-scummvm (branch `esp32p4-ev`, `backends/platform/esp32`)
- scummvm-tdeck: https://github.com/varna9000/scummvm-tdeck
- tab5adv: https://github.com/fiedoruk/tab5adv
- Tom's CYD-GoldBoxGameEngine: https://github.com/tomtombombadil/CYD-GoldBoxGameEngine (`src/boards/esp32s3_50_rgb.hpp`)
- ThirdEye: https://github.com/psi29a/thirdeye and https://mindwerks.net/projects/thirdeye/
- Waveshare 5": https://www.waveshare.com/esp32-p4-wifi6-touch-lcd-5.htm and https://docs.waveshare.com/ESP32-P4-WIFI6-Touch-LCD-5
- Waveshare 7" (LCD-X): https://docs.waveshare.com/ESP32-P4-WIFI6-Touch-LCD-X
- esptool, including `esp_rfc2217_server.py` and RFC2217 ports: https://docs.espressif.com/projects/esptool/
- ESP-IDF programming guide: RGB LCD (bounce buffers), MIPI-DSI LCD, PPA, SDMMC, I²S, `esp_codec_dev`
