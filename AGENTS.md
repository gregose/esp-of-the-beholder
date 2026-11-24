# Required development workflow

These root agent instructions are discovered automatically by GitHub Copilot CLI and Copilot coding agents. Follow them for every task; use [`docs/build.md`](docs/build.md) as the detailed, verified development guide.

## Environment

- Work only in the current session worktree, never the primary checkout. Run Git and USB/serial commands on the host. Run builds, tests, and capture decoding in SBX.
- SBX means the `sbx` CLI and its local `sandboxd` daemon. Never invoke `docker`, `docker compose`, Colima, or Docker Desktop. If `sbx` fails, stop and report; do not substitute another runtime. Ask Greg before widening SBX network policy.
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

- Replace the example sandbox name with one unique to this worktree. Confirm the SBX mount is this worktree and IDF reports v6.1.1 before continuing. Source `$IDF_PATH/export.sh` inside every SBX execution. Remove only the sandbox you created with `sbx rm "$SBX"` when finished.
- Keep ESP-IDF at v6.1.1 using the pinned image digest and bundled compiler. Keep ScummVM at `v2026.4.0`, commit `7d2709da5136866589f7602f5f5a7b17de03420e`. Make ScummVM changes only as small static `.patch` files; validate with `git apply --check` and stop on failure. Do not write custom string-replacement patchers.

## Hardware and data

- The USB-connected Sunton ESP32-8048S050 is the dedicated development device; flashing, resetting, and erasing it are approved, with no backup required. One agent/session owns the device at a time; if another session is using it, do not touch it.
- Discover and confirm the CH340 serial port each time; never assume a previous port. Full merged-image flashing can overwrite LittleFS `/scummvm-data`, including saves. RFC2217 exposure requires Greg's approval. Framebuffer screenshots do not prove physical-panel stability; that needs a human observation.
- Treat the microSD `games/` directory as Greg's read-only data: never write, format, or copy game files into source, firmware, CI, or published artifacts. Never put game data in the repository or contribute to ScummVM/upstream projects.

## Change workflow

- Use the GitHub issues roadmap (#22); make one issue per change and reference it in the branch, commits, and PR. Use `Closes #N` in the PR when appropriate. Greg reviews and merges PRs; never merge or enable auto-merge.
- For screenshots, use the shared helpers: `tools.host_device screenshot` to capture, `tools.decode_screenshot <capture.frames> <image.png|image.bmp>` in SBX to validate and convert, and `tools.bmp_to_png <project.bmp> <image.png>` in SBX for existing project BMPs (see `docs/build.md`). BMP conversion does not revalidate capture CRCs. Do not write ad-hoc BMP/PNG converters or frame decoders. Extend `tools/` with host tests and docs when a reusable helper is missing.
- For each feature, document its tooling, inputs/outputs, safety gates and limits, verified development/hardware loop, human-in-the-loop steps, and troubleshooting in `docs/build.md`; mark unverified behavior explicitly.
