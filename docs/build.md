# Development guide

Start here to build, test, or work on the firmware. Read [architecture and design decisions](decisions.md) before changing behavior and [AGENTS.md](../AGENTS.md) for workspace and device rules. Changes are tracked in the [issue roadmap](https://github.com/gregose/esp-of-the-beholder/issues/22), not in development logs.

## 1. Prepare an isolated SBX

Run Git and USB/serial on the host. Run builds, tests and capture decoding in SBX. Use only the current worktree. Check `sbx daemon status`; if stopped, use `sbx daemon start`. If SBX fails, stop and report rather than switching runtimes. Network-policy changes and RFC2217 exposure require maintainer approval.

```sh
SBX=esp-beholder-my-worktree  # choose a name unique to this worktree
sbx create --name "$SBX" --skills off --static-mcp none \
  --env GH_TOKEN= --env MCP_GATEWAY_URL= --env MCP_SENTINEL_TOKEN_NAME= \
  --template 'docker.io/espressif/idf:v6.1.1@sha256:4cdef32c405221e80ef70e7b00f2ae38231f9c269aec2fb96dc56de7acbe3a9d' \
  shell "$PWD"
sbx exec -w "$PWD" "$SBX" bash -lc '
  set -eu
  source "$IDF_PATH/export.sh" >/dev/null 2>&1
  idf.py --version
  xtensa-esp32s3-elf-gcc --version | head -1
  printf "worktree=%s\n" "$PWD"
  findmnt -rn -o TARGET,SOURCE,FSTYPE | grep " host\\["
  test "${GH_TOKEN+x}" = x && test -z "$GH_TOKEN"
  test "${MCP_GATEWAY_URL+x}" = x && test -z "$MCP_GATEWAY_URL"
  test "${MCP_SENTINEL_TOKEN_NAME+x}" = x && test -z "$MCP_SENTINEL_TOKEN_NAME"'
```

Confirm the mounted worktree and ESP-IDF **v6.1.1** before continuing. Source `$IDF_PATH/export.sh` inside every SBX execution. When finished, confirm ownership and run `sbx rm "$SBX"` for only the temporary sandbox you created.

## 2. Build and test in SBX

| `BOARD` | Target | Role |
|---|---|---|
| `waveshare-esp32-p4-wifi6-touch-lcd-5` | `esp32p4` | Primary platform and only browser installer target; select explicitly |
| `sunton` | `esp32s3` | Legacy ESP32-8048S050; remains the build script default |

Each board has separate defaults, partition CSV, and dependency lock. Both share `build/`; build sequentially. Unknown board selectors fail before cleanup. The [`toolchain lock`](../config/toolchain.lock.json) pins IDF and ScummVM; normal builds never fetch upstream ScummVM.

```sh
BOARD=waveshare-esp32-p4-wifi6-touch-lcd-5
REV=$(git rev-parse HEAD)
PROJECT_VENDOR_DIRTY_PATHS_JSON="$(git status --porcelain --untracked-files=all -- third_party/scummvm \
  | python3 -c 'import json,sys; print(json.dumps([line[3:] for line in sys.stdin.read().splitlines()]))')"
sbx exec -w "$PWD" -e BOARD="$BOARD" -e PROJECT_SOURCE_REV="$REV" \
  -e PROJECT_VENDOR_DIRTY_PATHS_JSON="$PROJECT_VENDOR_DIRTY_PATHS_JSON" \
  "$SBX" bash -lc '
    set -e
    source "$IDF_PATH/export.sh" >/dev/null 2>&1
    bash tools/build.sh'
sbx exec -w "$PWD" "$SBX" bash -lc '
  source "$IDF_PATH/export.sh" >/dev/null 2>&1 &&
  python -m unittest discover -s tests -v'
```

Use `-p 'test_<feature>.py'` for a targeted run. The installer packaging procedure below uses the locked Node version and runs the bundled frontend tests.

Debug (`-Og`, assertions enabled) is the default. To evaluate the opt-in performance profile add `-e BUILD_PROFILE=performance` to the build invocation (`-O2`, assertions disabled); explicitly use `debug` or omit the override to return to default. Both generate a fresh `build/sdkconfig` and apply the matching flags to ScummVM. Neither build success nor host work counters establish device speed or stability.

`dist/esp-of-the-beholder-$BOARD.bin` is the merged image and `.json` is its manifest. The manifest identifies the board, flash map, image size and hash, project revision and source hash, and ScummVM pin/hash/dirty paths. The source revision and dirty paths come from host Git because the worktree metadata is not mounted. Commit the intended firmware before hardware acceptance. Before another build, preserve any image, manifest, app, ELF, sdkconfig, partition table and logs needed for comparison or decoding. Report app size and free bytes/percentage against the smallest app partition; do not infer runtime headroom from flash size.

## 3. Host-only USB commands

Use a host virtual environment with `python -m pip install -r requirements-host.txt`. Never access a device another session is using; get authorization for writes on hardware not designated for development. Find the port on each run (`python -m serial.tools.list_ports -v`), confirm the physical board and run `flash_id` to confirm chip and size. That probe resets the board and cannot identify the PCB. The Waveshare uses **USB TO UART**, typically `/dev/cu.usbmodem*` on macOS, with chip `esp32p4`. Do not flash its onboard ESP32-C6. Sunton uses a CH340 UART and chip `esp32s3`.

```sh
# Set PORT to the verified device and CHIP to the matching chip.
CHIP=esp32p4  # Sunton: esp32s3, and ESPTOOL_BAUD=460800 below
python -m esptool --chip "$CHIP" --port "$PORT" flash_id
ESPTOOL_BAUD=921600 python -m tools.host_device flash --board "$BOARD" --port "$PORT" --confirm-layout-write
```

**Flash speed.** Write fast and let esptool verify each write's hash. Use 921600 on the Waveshare and 460800 on the Sunton, whose CH340 link is unreliable at 921600. If the connection or hash verification fails, confirm port and ownership and retry the same write at 115200. Never switch from an app-only write to a layout write. Read flash (for example, the partition-table comparison below) at 115200, because faster reads have returned corrupted data on both boards. The helper defaults to `ESPTOOL_BAUD` or, if unset, 115200 so that an unconfigured run uses the speed that works on every link.

**Full layout writes can overwrite NVS and LittleFS saves**, even without an explicit erase. Use only the matching image; the helper checks its sidecar, not the physical board. Keep the microSD `games/` directory read-only to development tooling. Never format it or copy user games into source, CI, firmware or artifacts.

### App-only flash when preserving saves

Confirm the installed table matches the new table before writing just the application. Use a fresh capture directory. Do not fall back to a layout write when preserving saves.

```sh
mkdir -p captures/run-1
python -m esptool --chip "$CHIP" --port "$PORT" --baud 115200 \
  read_flash 0x8000 0xc00 captures/run-1/installed-partition-table.bin
sbx exec -w "$PWD" -e BOARD="$BOARD" -e EXPECTED_REV="$REV" "$SBX" bash -lc '
set -eu
source "$IDF_PATH/export.sh" >/dev/null 2>&1
cmp captures/run-1/installed-partition-table.bin build/partition_table/partition-table.bin
python - <<PY
import os
import sys
from pathlib import Path
from tools.host_device import load_manifest
from tools.write_manifest import source_tree_sha256, scummvm_source_tree_sha256
sys.path.insert(0, os.path.join(os.environ["IDF_PATH"], "components/partition_table"))
from gen_esp32part import PartitionTable
board = os.environ["BOARD"]
table = PartitionTable.from_binary(Path("build/partition_table/partition-table.bin").read_bytes())
table.verify()
parts = {p.name: p for p in table}
app_part, data = parts["factory"], parts["scummdata"]
expected = {
    "sunton": (0xb00000, 0xb10000, 0x400000),
    "waveshare-esp32-p4-wifi6-touch-lcd-5": (0xc00000, 0xc10000, 0x800000),
}
if ((app_part.type, app_part.subtype, app_part.offset, data.type, data.subtype)
        != (0, 0, 0x10000, 1, 0x83)
        or (app_part.size, data.offset, data.size) != expected[board]):
    raise SystemExit("Unexpected partition layout; do not flash")
stem = Path("dist") / f"esp-of-the-beholder-{board}"
image = stem.with_suffix(".bin")
m = load_manifest(image, stem.with_suffix(".json"), board)
app = Path("build/esp_of_the_beholder.bin").read_bytes()
merged = image.read_bytes()
if (not app or ((len(app) + 4095) // 4096) * 4096 > app_part.size
        or merged[app_part.offset:app_part.offset + len(app)] != app
        or m["source_revision"] != os.environ["EXPECTED_REV"]
        or m["source_tree_sha256"] != source_tree_sha256()
        or m["scummvm"]["source_tree_sha256"] != scummvm_source_tree_sha256()):
    raise SystemExit("App, manifest or current source mismatch; do not flash")
print("Verified:", board, m["source_revision"], m["scummvm"]["dirty_paths"])
PY'
# Run only after the checks above succeed.
python -m esptool --chip "$CHIP" --port "$PORT" --baud "${ESPTOOL_BAUD:-921600}" \
  write_flash 0x10000 build/esp_of_the_beholder.bin
```

Set `ESPTOOL_BAUD=460800` for the Sunton. Record esptool's hash verification. On a connection or verification failure, retry the same app-only write at 115200, following the flash-speed rule above.

### Serial, screenshots and diagnostics

All commands require `--port`; `flash` and `screenshot` also accept `--board "$BOARD"`. Runtime serial defaults to `ESP_SERIAL_BAUD` or 230400; flash baud is separate. Use fresh output filenames. Only attach `--manifest` when independently known to match the installed firmware (`screenshot` otherwise looks for the selected board's local manifest). Captures contain raw output and may contain private data; review before sharing.

```sh
MANIFEST="dist/esp-of-the-beholder-$BOARD.json"
python -m tools.host_device monitor --port "$PORT" --seconds 15 --reset \
  --output captures/boot.raw --manifest "$MANIFEST"
python -m tools.host_device screenshot --board "$BOARD" --port "$PORT" \
  --output captures/screen.frames --manifest "$MANIFEST"
python -m tools.host_device memory --port "$PORT" \
  --log-output captures/memory.raw
sbx exec -w "$PWD" "$SBX" bash -lc '
  set -e
  source "$IDF_PATH/export.sh" >/dev/null 2>&1
  python -m tools.decode_screenshot captures/screen.frames captures/screen.png
  grep -aE "source=|psram|touch|SD|ready" captures/boot.raw
  grep -a "memory: requested" captures/memory.raw'
```

Screenshot requests prefer compression; use `--raw` for legacy firmware. Decode to `.png` or `.bmp`; the decoder verifies complete frames and CRC. `python -m tools.bmp_to_png input.bmp output.png` in SBX converts an existing project BMP but cannot revalidate its capture. For crashes, preserve the exact built ELF beside the manifest and run `python -m tools.decode_backtrace captures/boot.raw captures/run-1/firmware.elf --output captures/run-1/backtrace.txt` in SBX.

For input use `python -m tools.host_device <command> --help`: `tap X Y` (or `--button right`), `press --hold-ms 700 X Y`, `drag X1 Y1 X2 Y2`, `key 13` (Enter), and `text 'AB'` with the same port option; add `--log-output` for evidence. Coordinates are logical panel pixels. See [protocol reference](serial-protocol.md). A serial ACK only means the request was accepted. Framebuffer screenshots cannot prove physical panel stability; ask a person to observe flicker, boot blanking, audio, battery indications and sustained gameplay on the board.

Use on-demand memory sampling with an authorized device; the serial task takes one heap checkpoint before ACK. Compare free and largest-block sizes by capability and note allocation failures. Its stack watermark is **the serial task's**, not the game's. Keep periodic heap walks out of gameplay polling.

### Screenshot save (neutral party)

Use only `SCREENSHOT PARTY`: Waveshare EOB `eob` manual slot 3 (`/scummvm-data/saves/eob.003`, level 1) or EOB2 `eob2` manual slot 60 (`/scummvm-data/saves/eob2.060`, forest). Use neutral role names FIGHTER, CLERIC, MAGE and THIEF. Hold the selector tile to reach the original title and choose **Load Game In Progress**, or use **Camp > Game Options > Load Game**. Select by label, never the **Autosave** row (slot 999). For EOB2, page down to slot 60 before capturing the list. Never capture private labels, overwrite or rename an existing neutral slot, or commit a save. If a neutral save is missing, create it in a confirmed empty slot and document the new location.

Playing can replace the rolling autosave and the boot resume target. To preserve the rolling save, turn **Game auto save** off before entering gameplay; restore it in Camp and reset before returning to gameplay. The preference is application-wide; manual saves still affect continuation. Disclose changed resume state when handing back the device.

### README artwork

Keep gameplay captures CRC-validated and free of private save details. The banner source, [`readme-banner.html`](readme-banner.html), uses the installer art/fonts and `docs/images/dungeon.png`. Serve the repo on loopback and run on the host:

```sh
python3 -m http.server 8767 --bind 127.0.0.1  # separate terminal; stop after rendering
"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" --headless=new \
  --disable-gpu --hide-scrollbars --force-device-scale-factor=1 \
  --window-size=1280,640 --virtual-time-budget=3000 \
  --screenshot="$PWD/docs/images/readme-banner.png" \
  http://127.0.0.1:8767/docs/readme-banner.html
```

## Browser installer

The [installer and field guide](https://www.nullmethod.com/esp-of-the-beholder/) target only the **Waveshare ESP32-P4-WIFI6-Touch-LCD-5**. Use desktop Chrome or Edge and its USB TO UART port. **First-time install** writes the complete layout. **Update** writes only the app if the on-device bootloader, layout and engine compatibility match; stop on mismatch rather than upgrading destructively without approval. The web build is debug, requires the supported ESP32-P4 revision and 32 MB flash, and checks payload sizes, hashes, layout and source provenance. A staged build does not verify physical Web Serial behavior.

The [firmware workflow](../.github/workflows/firmware.yml) builds from exported tracked inputs, runs host tests, verifies the dependency lock and unmodified vendor source, and packages both payloads. Pull requests build and test without uploading anything. Every push to `main` publishes a release and deploys the installer with its firmware to Pages. The release and deploy jobs first require `main` to still point at the run's commit, so a superseded or re-run older build fails instead of replacing newer firmware. To test a staged `dist/installer` locally, serve **only that directory** with `python3 -m http.server 8000 --bind 127.0.0.1`.

Workflow `uses:` lines pin each action to a full commit SHA with its release tag as a trailing comment (`@<sha> # vX.Y.Z`). [`actions.lock`](../.github/workflows/actions.lock) also locks every action, including transitive ones, and records the tag each SHA came from, and Actions refuses to start a run (`startup_failure`) if the workflow uses an action that isn't locked. Never edit the lockfile by hand. After adding, removing or bumping a `uses:` line, regenerate it from the worktree root with the [`gh actions-lock`](https://docs.github.com/en/actions/how-tos/secure-your-work/lock-workflow-dependencies) extension (`gh extension install github/gh-actions-lock`), then check it and review the diff of changed commits:

```sh
gh actions-lock --no-narrow
gh actions-lock --verify
```

`--no-narrow` keeps the SHA-pinned `uses:` lines as written; without it the tool rewrites them to tags. To bump an action, resolve the new release tag to its commit (dereference annotated tags), update the SHA and comment, then regenerate. Use `gh actions-lock --relock` only after checking the upstream history of a tag that moved.

Never upload private ZIPs, payloads, logs or captures to Pages. Review [source and license obligations](scummvm.md#navigating-and-changing-source) before changing what is distributed.

### Firmware releases

Each push to `main` also publishes a [GitHub Release](https://github.com/gregose/esp-of-the-beholder/releases) tagged `fw-YYYYMMDD-<rev12>`. The build job computes the tag once, from the UTC date of the commit's committer timestamp, and passes it to `tools.package_installer` as `PROJECT_RELEASE_TAG`. The packager writes it to `latest.json` as `release`. Before any device is connected, the installer panel shows "Installs fw-…" linked to that release, plus a link to the build details. The Builds section shows "Current firmware: <tag>" and the versioned download names. The build profile isn't shown to users. The release job publishes exactly the tag named in `latest.json`, after checking its format and revision suffix. The release is a normal release marked as latest. It contains the exact bytes Pages serves (`esp-of-the-beholder-<tag>-app.bin`, `esp-of-the-beholder-<tag>-install.bin`, `manifest.json`), plus `firmware-notices.txt`, `GPL.txt`, `install.txt` (a readme for the release files; the packager fills in its `{tag}` placeholders) and `SHA256SUMS`. The manifest records the tag as `release`, and the payload file names carry it on Pages, in the release and in the Builds section. There is no offline installer ZIP in the release. Its job has write permissions, so it never checks out or runs repository code. It does the following in order:

1. Requires `main` to still point at this commit.
2. Unpacks the Pages artifact and requires that `latest.json`, the manifest hash and every manifest entry match the build.
3. Attests build provenance for both binaries and the manifest.
4. Creates a draft, uploads the assets and then publishes it, as release immutability requires.

Deploy runs only after the release succeeds, so Pages never offers firmware without a matching release. A rerun accepts an existing published release only if its manifest is identical, and it deletes leftover drafts. A rebuild that differs in any byte fails rather than diverging from an immutable release. Verify a download with `sha256sum -c SHA256SUMS` and `gh attestation verify esp-of-the-beholder-<tag>-app.bin -R gregose/esp-of-the-beholder`. Release immutability and tag rulesets are repository settings managed by the maintainer. Pull request runs don't run the release job.

### Installer development

The [installer architecture](decisions.md#browser-installer) lists the modules and safety invariants. `tests/test_installer.py` (part of the host suite) covers site contents. `web/test.js` holds the browser-logic tests. `tools.package_installer` installs the locked npm dependencies, bundles `installer.js` and `checks.js`, stages the site and runs `node --test checks.js` against them, so run the packaging reproduction below after changing `web/`. These tests use simulated serial links; they do not verify physical Web Serial behavior.

To diagnose a connection or write, open the installer with `?debug=1`. The **USB diagnostics** panel records each link attempt: ROM and requested rates, configured rate, stage timings, reset and SYNC counts, a failure reason from a fixed list, and transfer progress. The trace never includes raw serial data or loader error text, and it stays in the tab until you choose **Copy trace**. Compare the failing stage with the safety invariants before changing loader behavior.

To reproduce packaging in a fresh SBX from a committed revision and clean index:

```sh
test ! -e dist/installer-source &&
git diff --cached --quiet HEAD &&
git checkout-index --all --prefix="$PWD/dist/installer-source/" &&
sbx exec -w "$PWD" -e PROJECT_SOURCE_REV="$(git rev-parse HEAD)" \
  -e PROJECT_RELEASE_TAG="fw-$(TZ=UTC git log -1 --format=%cd --date=format-local:%Y%m%d)-$(git rev-parse HEAD | cut -c1-12)" \
  -e PROJECT_VENDOR_DIRTY_PATHS_JSON='[]' -e BOARD=waveshare-esp32-p4-wifi6-touch-lcd-5 \
  -e BUILD_PROFILE=debug -e WEB_INSTALLER=1 "$SBX" bash -lc '
    set -e
    source "$IDF_PATH/export.sh" >/dev/null 2>&1
    python -m pip install nodejs-wheel==24.19.0
    test ! -e /tmp/firmware-build
    cp -a dist/installer-source /tmp/firmware-build
    cd /tmp/firmware-build
    python -m unittest discover -s tests
    sha256sum "dependencies.$BOARD.lock" > /tmp/component.sha256
    bash tools/build.sh
    sha256sum -c /tmp/component.sha256
    python -m tools.package_installer'
```

The pinned IDF image has no Node.js. The repro installs `nodejs-wheel==24.19.0`, which matches CI's `actions/setup-node` version and puts `node` and `npm` on the path. `npm ci` then fetches the exact `web/package-lock.json` dependencies. Both steps need network access in SBX; with a matching Node 24.19.0 already on the path, skip the wheel. Change the Node pin in the workflow and here together.

## Troubleshooting

| Symptom | Check |
|---|---|
| Missing compiler or wrong target | Verify SBX mount and pin; source IDF in the same shell and use the matching board selector. |
| ScummVM change does not rebuild | Use `tools/build.sh` rather than incremental `idf.py build`; inspect the vendor hash and dirty paths. |
| Serial timeouts or invalid frames | Confirm port, sole ownership, runtime baud and matching board; use raw screenshot mode for older images. Inspect the UART capture before retrying. |
| Game not detected | Check SD mount and supported DOS data in its own `games/` directory; do not modify or upload anyone's game files. |
| Display corruption or flicker | Compare CRC-validated screenshots with human panel observation. Confirm board rotation/placement and buffer invalidation; leave Sunton VSYNC restart off. |
| Installer cannot connect or preserve saves | Confirm supported browser, USB TO UART, trusted manifest and matching boot/layout/engine. Do not bypass compatibility checks. |
