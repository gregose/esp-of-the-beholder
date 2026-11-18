# ScummVM source patches

These reviewable unified diffs target the pinned ScummVM commit
`7d2709da5136866589f7602f5f5a7b17de03420e`. `tools/prepare_scummvm.sh`
checks each patch with `git apply --check` and applies it to a clean checkout.
Patch-file hashes identify the patched source cache and are recorded in the
firmware manifest.

- `0001-esp32-kyra-build.patch` adds the ESP32-S3 configure tuple and IDF
  component build needed by the Sunton app. It enables Kyra's EOB subengine
  only, disables full-engine detection and the unused MT-32 emulator, and
  supplies the POSIX filesystem and null-mixer implementation files required
  by this backend.
- `0002-esp32-recursive-autodetect.patch` allows recursive auto-detection only
  for ESP builds. The launcher restricts that scan to Kyra EOB1 on the
  read-only SD mount; other ScummVM targets retain their existing behavior.

The patches add no game data or demo assets. `kyra.dat` is ScummVM engine data,
not a game, and is the only ScummVM data file placed in the firmware image.
Keep changes narrow and independently reviewable; consider upstreaming general
ScummVM fixes separately from Sunton-specific integration.
