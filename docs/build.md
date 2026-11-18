# Build and host loop

## Pinned baseline

`config/toolchain.lock.json` pins the ESP-IDF 6.1.1 image by OCI digest and ScummVM `v2026.4.0` by its peeled Git commit. The IDF image supplies the Xtensa compiler and esptool. M2 adds Sunton display, touch, read-only SD smoke, and serial-input/screenshot code; ScummVM and audio are not integrated.

The connected Sunton board's physical flash capacity was reported as 16 MB by a read-only `esptool flash-id` probe. `sdkconfig.defaults` selects that capacity; the exact board/module SKU remains unverified. The M1 default partition table is only a build baseline, not a product partition layout.

## Build and tests in SBX

Create the local sandbox for this worktree using the approved no-credentials/no-MCP pattern and the pinned image. Keep the worktree mounted at the same absolute path. Source the image's actual export script inside every command:

```sh
SBX=esp-beholder-m1-sunton
REV=$(git rev-parse HEAD)
sbx exec -e PROJECT_SOURCE_REV="$REV" -w "$PWD" "$SBX" bash -lc \
  'source "$IDF_PATH/export.sh" >/dev/null 2>&1 && bash tools/build.sh'
sbx exec -w "$PWD" "$SBX" bash -lc \
  'python -m unittest discover -s tests -v'
```

The build starts clean, sets the target to `esp32s3`, compiles the startup firmware, merges the IDF flash segments into `dist/esp-of-the-beholder-sunton.bin`, and writes a JSON sidecar with the source commit and worktree tree hash, toolchain identity, flash offsets, image size, SHA-256, and an explicit no-game-data field. The merged raw image is compact (it is not padded to all 16 MB), but includes `0xFF` between flash segments. The manifest records bootloader at `0x0`, partition table at `0x8000`, and app at `0x10000`.

All builds, tests, and screenshot decoding/conversion run in SBX. For a raw screenshot-frame capture shared in the worktree:

```sh
sbx exec -w "$PWD" "$SBX" bash -lc \
  'python -m tools.decode_screenshot captures/screen.frames captures/screen.bmp'
```

The M1 decoder outputs a BMP from a complete, CRC-checked RGB565 transfer; it does not fabricate a screenshot when the capture is incomplete.

## Host-only USB commands

Install the small host dependencies in a host Python virtual environment (not in the SBX):

```sh
python3 -m venv .venv-host
. .venv-host/bin/activate
python -m pip install -r requirements-host.txt
```

`python -m tools.host_device monitor` captures raw UART bytes and writes timestamp/hash metadata alongside them. Its build-manifest field is empty unless `--manifest` is given for firmware independently known to be installed; it must not be used to attribute logs from an unknown preexisting image to the latest build. `screenshot`, `tap`, `drag`, `key`, and `text` use the M2 protocol endpoint.

The flash command is deliberately gated:

```sh
python -m tools.host_device flash --port /dev/cu.usbmodem... \
  --confirm-layout-write
```

It writes the bootloader, partition table, app, and bytes between those segments; the intervening `0xFF` can erase existing NVS/settings. Greg has authorized these writes, full erasure, and partition changes on his dedicated Sunton development board without repeated approval. Confirm its identity first if ambiguous; obtain appropriate approval before destructive writes to other devices. This authorization does not cover formatting or deleting an SD card or game files. The explicit command-line confirmation remains a safeguard against accidental layout writes.

For M2, request a raw screenshot capture on the host and decode it in SBX:

```sh
python -m tools.host_device screenshot --port /dev/cu.usbmodem... \
  --output captures/screen.frames
sbx exec -w "$PWD" "$SBX" bash -lc \
  'python -m tools.decode_screenshot captures/screen.frames captures/screen.bmp'
```

## M1 verification and limits

Verified with the actual `espressif/idf:v6.1.1` environment: `idf.py --version` reported ESP-IDF v6.1.1, the bundled compiler reported Xtensa GCC 15.2.0, and IDF listed ESP32-S3 and ESP32-P4 targets. A clean minimal ESP32-S3 build succeeded. The maintained-target firmware build also succeeded; its app image was 0x29810 bytes and the merged image was 235,536 bytes. The exact image checksum and build identity are in the generated sidecar.

The read-only host follow-up found one matching USB serial port. Before flashing, a five-second capture returned 0 bytes from unidentified firmware. `esptool flash-id` reported ESP32-S3 revision v0.2 and 16 MB physical flash, then issued a hard reset; this identifies the silicon and flash capacity, not the board/module SKU. After explicit approval, the host tool wrote the merged image without a full-chip erase; esptool verified the written hash. A bounded post-write capture contained 1,974 bytes, its sidecar hash matched, and the startup log reported source revision `0dbe51933cc40cbff19334dadee2aa1a5f1fed6a`, ESP-IDF v6.1.1, and target `esp32s3`.

## M2 evidence to date

The connected PCB is marked `ESP32-8048S050`; user photos show R17 unpopulated. Revision `d2754e930d3de2e19fdd82e030dbe4a221d5743d` reports 8 MiB octal PSRAM with the IDF memory test passing, initializes the RGB driver with internal bounce buffers, identifies GT911 at `0x5d` without driving GPIO18, and checks the `games/` directory using a disk adapter that refuses all writes. The card's contents remain user-owned.

The boot log reports 358,015 bytes free internal heap and 8,386,156 bytes free PSRAM before display setup, and 270,763 / 7,612,052 bytes respectively after display, touch, serial, and SD initialization. These are runtime snapshots, not ScummVM memory requirements. The first SD mount attempt crashed because its FatFS object was not initialized; the revision above fixes it and the subsequent bounded boot completed.

Three complete 800×480 RGB565 framebuffer captures decoded successfully in SBX. The first two took approximately 68.06 seconds each over 115200 baud; the third device-side measurement was 68.039 seconds. Its free internal heap was 279,575 bytes before and after the transfer and free PSRAM was 7,612,052 bytes before and after. The framebuffer is locked during capture; physical input can queue, but a full queue is reported rather than silently accepted.

The second capture showed changes after acknowledged injected touch/drag, key, and text commands; a separate raw log records each kind reaching the device input consumer. The framebuffer comparison is not proof of physical panel stability. Greg observed stable vertical color bars without flicker, shimmer, tearing or drift on revision `d2754e930d3de2e19fdd82e030dbe4a221d5743d`; this is a short human observation, not a long-duration stability test. During Greg's physical tap and drag test on that revision, the device log recorded GT911 down, move and up events in the input consumer, including near-edge coordinates. This is separate from the injected-input test.

The local, ignored evidence under `captures/` includes `m2-boot-fixed.raw`, `m2-physical-touch.raw`, `m2-input-and-capture.raw`, and the decoded `m2-screen-1.png` and `m2-screen-2.png`. Capture sidecars contain build identity and hashes; these files are not game data and are not firmware inputs.
