# ScummVM source patches

This is the active workflow only until issue #26 migrates the checkout. The
planned replacement, including direct vendor edits without patch export or
reapplication, is described in [ScummVM development](../../docs/scummvm.md).

These reviewable unified diffs target the pinned ScummVM commit
`7d2709da5136866589f7602f5f5a7b17de03420e`. `tools/prepare_scummvm.sh`
checks each patch with `git apply --check` and applies it to a clean checkout.
Patch-file hashes identify the patched source cache and are recorded in the
firmware manifest.

Author patches in a separate, reusable worktree inside SBX, not in the
preparation/build checkout. Create it once from the pinned commit, apply and
commit the preceding patch series as the local baseline, then edit actual
ScummVM source files and let Git generate the next patch:

```sh
AUTHORING_DIR="$HOME/src/scummvm-authoring"
SCUMMVM_COMMIT=7d2709da5136866589f7602f5f5a7b17de03420e
git -C "$SCUMMVM_DIR" worktree add -b esp-beholder-authoring \
  "$AUTHORING_DIR" "$SCUMMVM_COMMIT"
git -C "$AUTHORING_DIR" apply --check patches/scummvm/0001-esp32-kyra-build.patch
git -C "$AUTHORING_DIR" apply patches/scummvm/0001-esp32-kyra-build.patch
git -C "$AUTHORING_DIR" add -- configure backends/platform/esp32/esp32.mk \
  backends/platform/esp32/components/scummvm/CMakeLists.txt \
  backends/platform/esp32/components/scummvm/idf_component.yml
git -C "$AUTHORING_DIR" commit -m "ScummVM ESP32 patch baseline"
# Edit source files in AUTHORING_DIR, then export only the files for this patch:
git -C "$AUTHORING_DIR" diff --unified=3 HEAD -- base/commandLine.cpp \
  > patches/scummvm/0002-esp32-recursive-autodetect.patch
```

Reuse `AUTHORING_DIR` for later edits; do not run the preparation script there,
amend its baseline commit, or push it to a remote. Commit each preceding patch
as a local baseline before authoring the next one, export only the files changed
by that patch, and validate the full patch series on a clean pinned checkout.
This keeps earlier patches out of later diffs while reusing the existing Git
objects without a fork or another source download.

- `0001-esp32-kyra-build.patch` adds the ESP32-S3 configure tuple and IDF
  component build needed by the Sunton app. It enables Kyra's EOB subengine
  only, disables full-engine detection and the unused MT-32 emulator, and
  supplies the POSIX filesystem and null-mixer implementation files required
  by this backend.
- `0002-esp32-recursive-autodetect.patch` allows recursive auto-detection only
  for ESP builds. It also passes the detected game's actual directory to the
  engine; otherwise ScummVM receives only the search root and reports missing
  game data when the game is nested. The launcher restricts the scan to Kyra
  EOB1 on the read-only SD mount; other ScummVM targets retain their behavior.
- `0003-kyra-text-input-order.patch` stops scanning at the first key-down in
  the EOB text-input event list. The input loop removes one event at a time;
  without this fix a burst such as `GREG` is rendered as `GGGG`. This
  platform-independent correction is a candidate for upstream.

The patches add no game data or demo assets. `kyra.dat` is ScummVM engine data,
not a game, and is the only ScummVM data file placed in the firmware image.
Keep changes narrow and independently reviewable; consider upstreaming general
ScummVM fixes separately from Sunton-specific integration.
