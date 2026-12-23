# Required development workflow

These root agent instructions are discovered automatically by GitHub Copilot CLI and Copilot coding agents. Follow them for every task; use [`docs/build.md`](docs/build.md) as the detailed, verified development guide.

## Environment

- Work only in the current session worktree, never the primary checkout. Run Git and USB/serial commands on the host. Run builds, tests, and capture decoding in SBX.
- SBX means the `sbx` CLI and its local `sandboxd` daemon. Never invoke `docker`, `docker compose`, Colima, or Docker Desktop. If `sbx` fails, stop and report; do not substitute another runtime. Get maintainer approval before widening SBX network policy.
- Use a unique sandbox name for this worktree. Check `sbx daemon status`; if it reports stopped, run `sbx daemon start`. From the worktree root:

  ```sh
  SBX=esp-beholder-unique-worktree
  sbx create --name "$SBX" --skills off --static-mcp none \
    --env GH_TOKEN= --env MCP_GATEWAY_URL= --env MCP_SENTINEL_TOKEN_NAME= \
    --template 'docker.io/espressif/idf:v6.1.1@sha256:4cdef32c405221e80ef70e7b00f2ae38231f9c269aec2fb96dc56de7acbe3a9d' \
    shell "$PWD"
  sbx exec -w "$PWD" "$SBX" bash -lc \
    'set -eu
     source "$IDF_PATH/export.sh" >/dev/null 2>&1
     idf.py --version
     xtensa-esp32s3-elf-gcc --version | head -1
     printf "worktree=%s\n" "$PWD"
     findmnt -rn -o TARGET,SOURCE,FSTYPE | grep " host\\["
     test "${GH_TOKEN+x}" = x && test -z "$GH_TOKEN"
     test "${MCP_GATEWAY_URL+x}" = x && test -z "$MCP_GATEWAY_URL"
     test "${MCP_SENTINEL_TOKEN_NAME+x}" = x && test -z "$MCP_SENTINEL_TOKEN_NAME"'
  ```

- Replace the example sandbox name with one unique to this worktree. Confirm the SBX mount is this worktree and IDF reports v6.1.1 before continuing. Source `$IDF_PATH/export.sh` inside every SBX execution. When finished, confirm `$SBX` is the temporary sandbox this session created; remove only that sandbox with `sbx rm "$SBX"` (or `sbx rm --force "$SBX"` to skip confirmation). Never remove another session's sandbox.
- Keep ESP-IDF at v6.1.1 using the pinned image digest and bundled compiler. Keep ScummVM at `v2026.4.0`, commit `7d2709da5136866589f7602f5f5a7b17de03420e`; its full source is vendored at `third_party/scummvm`. Normal builds must not fetch upstream or regenerate/apply patches. Do not write custom string-replacement patchers.
- Debug is the default build profile (`-Og`, assertions enabled). Only use
  `BUILD_PROFILE=performance bash tools/build.sh` when explicitly selecting
  the opt-in `-O2`/disabled-assertion candidate; never adopt it by default.
  Both profiles use a fresh `build/sdkconfig` and align ScummVM's external
  compiler flags. See `docs/build.md` for selection, output preservation,
  size/headroom reporting and unverified hardware behavior.
- Two boards are implemented. `BOARD=sunton` remains the default: ESP32-8048S050,
  `esp32s3`, `sdkconfig.defaults`, `dependencies.lock`,
  `partitions.csv` and `dist/esp-of-the-beholder-sunton.*`; keep its accepted
  configuration (including VSYNC restart off) unchanged.
  `BOARD=waveshare-esp32-p4-wifi6-touch-lcd-5` (display name "Waveshare
  ESP32-P4-WIFI6-Touch-LCD-5", source files `main/board_waveshare_esp32_p4_wifi6_touch_lcd_5*`)
  is the primary platform but must always be selected explicitly: `esp32p4`,
  its own `sdkconfig.defaults.<board>`, `partitions.<board>.csv`,
  `dependencies.<board>.lock` and `dist/esp-of-the-beholder-<board>.*`. Do not
  make it the default or call it a generic P4. Pass `BOARD` into SBX
  explicitly; unknown boards fail before output cleanup. Both boards share
  `build/`, so build them sequentially and flash only the matching artifact.
- Keep board initialization and screenshots behind `main/board.h`, and
  presentation/geometry behind `main/board_display.h`. Pins, panel/touch/SD
  drivers and board components stay in the board's CMake source group; do not
  add board conditionals to game, input, native UI, filesystem policy,
  composition or protocol code. The P4 presents a 1280x720 logical landscape
  surface rotated into its 720x1280 portrait panel with pure-C
  `main/panel_rotate.c` (extend `tests/test_panel_rotate.py`); touch uses the
  matching inverse mapping. Do not copy Sunton bounce-buffer/cache/restart
  tuning or MAX98357 audio assumptions onto the P4. See `docs/build.md`.

## Changing vendored ScummVM

The following workflow applies to the vendored ScummVM source. See [`docs/scummvm.md`](docs/scummvm.md).

- Edit `third_party/scummvm` directly, without exporting or reapplying patches. Keep changes minimal; prefer backend or hook changes in `main/` where possible.
- Use separate `scummvm:` commits, one logical change each, with rationale. Separate engine changes from subtree imports/updates and, when possible, from backend changes in `main/`.
- Record each downstream modification with a date, paths and reason in the downstream modifications record; preserve upstream notices and applicable component terms.
- Audit committed changes against the pristine upstream tree ID recorded in `config/toolchain.lock.json`, and inspect unstaged and staged vendor edits separately.
- Only dedicated import/update PRs run `git subtree`; preserve its ancestry and land those PRs with **Create a merge commit**. The maintainer reviews and merges.
- On this host, invoke subtree with `env -u GIT_EXEC_PATH PATH="/opt/homebrew/bin:$PATH" /opt/homebrew/bin/git subtree ...`; see [`docs/scummvm.md`](docs/scummvm.md) for other macOS hosts and missing dependencies. Do not change global Git settings or install Git silently.
- Keep builds out of the vendor source, identify dirty vendor inputs in the manifest, and validate in SBX. Do not claim firmware or hardware acceptance from source-tree equivalence alone.

## Hardware and data

- The USB-connected Sunton ESP32-8048S050 and Waveshare
  ESP32-P4-WIFI6-Touch-LCD-5 are dedicated development devices; flashing,
  resetting, erasing and repartitioning either are approved, with no backup
  required. One agent/session owns a device at a time; if another session is
  using it, do not touch it.
- Discover and confirm the port and chip each time; never assume a previous
  port. The Sunton is a CH340 UART (`esptool` reports ESP32-S3). The P4 uses
  its USB-to-UART port (macOS `/dev/cu.usbmodem*`; `esptool` reports ESP32-P4)
  and pass `--board waveshare-esp32-p4-wifi6-touch-lcd-5` to `tools.host_device`.
  Never flash a Sunton image to the P4 or vice versa, and never flash the P4's
  onboard ESP32-C6. Full merged-image flashing can overwrite LittleFS
  `/scummvm-data` (settings, `kyra.dat` and pre-#83 save copies); saves live on
  the microSD card. Use the documented app-only flash to keep settings. RFC2217 exposure requires maintainer approval. Framebuffer screenshots do
  not prove physical-panel stability; that needs a human observation.
- Storage boundary (#83): saves and `resume-*` records live in
  `/sdcard/beholder/saves/`, shared by both games. Firmware writes only below
  `/sdcard/beholder/` on the card and `/scummvm-data` on internal flash,
  through `main/save_storage.c` (`save_storage_write_allowed`, temp/`.new`/
  `.bak` commits, boot recovery and the one-time copy from LittleFS). Never
  add another card writer, fall back to internal flash when the card is
  missing, full or read-only, or move settings (`scummvm.ini`, `kyra.dat`,
  preferences) to the card. Keep save files in stock ScummVM format and naming
  so they stay portable to other handhelds and desktop ScummVM. EOB's
  original-save import stays off and EOB II finds EOB I saves through the
  backend's `configureSaveSharing`, not engine edits.
- Treat microSD `games/` as read-only user data: never write, format, or copy game files into source, firmware, CI, or published artifacts. Never put game data in the repository or contribute to ScummVM/upstream projects.

## Display

- Keep panel geometry out of game and backend code. The backend reports a `scanout_source_t` and source-space damage through `board_display_present()` (`main/board_display.h`); the board layer chooses panel size, placement, buffering and push. Compose with the pure-C `display_present`/`scanout_fill` code, and extend `tests/test_scanout_fill.py` so it still matches the reference output pixel for pixel. See `docs/build.md`.
- Preserve accumulated damage for each destination buffer, including inactive buffers; invalidate both after geometry/source changes or uncertain swaps. Report in-place cursor shape edits as damage, compare palette contents rather than pointer identity, and keep game and generic GUI overlay damage separate (EOB's native keyboard draws into the game). Validate multi-frame pixel equivalence and work counters in SBX; host counts do not establish device speed or physical stability.

## Change workflow

- Periodic Game auto save (`CONFIG_BEHOLDER_GAME_AUTOSAVE`, #68) and boot-selector
  continuation (`CONFIG_BEHOLDER_CONTINUE_LAST_SAVE`, #71) are independent
  features. The game preference controls only periodic save creation.
  Continuation records every committed gameplay save, manual or autosave,
  and never reads that preference. Keep their code gates and doc sections
  separate; they interact only through ordinary save files. Preserve the
  compatible `game_autosave` setting and `resume-*` record filenames.

- Open GitHub issues are the roadmap; make one issue per change and reference it in the branch, commits, and PR. Use `Closes #N` in the PR when appropriate. The maintainer reviews and merges PRs; never merge or enable auto-merge.
- For screenshots, use the shared helpers: `tools.host_device screenshot` to capture, `tools.decode_screenshot <capture.frames> <image.png|image.bmp>` in SBX to validate and convert, and `tools.bmp_to_png <project.bmp> <image.png>` in SBX for existing project BMPs (see `docs/build.md`). BMP conversion does not revalidate capture CRCs. Do not write ad-hoc BMP/PNG converters or frame decoders. Extend `tools/` with host tests and docs when a reusable helper is missing.
- Take gameplay, party and save-menu screenshots only from the [neutral screenshot saves](docs/build.md#screenshot-save-neutral-party), never the rolling Autosave (slot 999) or private saves. Never overwrite or rename an existing neutral save, or commit any save.
- Document tooling, inputs/outputs, safety gates, reproducible checks and troubleshooting in the [development guide](docs/build.md) or its linked feature guide. Mark unverified behavior explicitly; keep session logs and private evidence out of the documentation.
- Keep periodic heap walks out of gameplay event polling. Preserve startup checkpoints and allocation-failure reporting; request a one-shot checkpoint with `tools.host_device memory --port "$PORT" --log-output captures/memory.raw` only when device access is authorized. See the memory diagnostics workflow in [`docs/build.md`](docs/build.md).
