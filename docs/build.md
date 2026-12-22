# Build and host loop

## Pinned baseline

`config/toolchain.lock.json` pins the ESP-IDF 6.1.1 image by OCI digest and ScummVM `v2026.4.0` by its peeled Git commit. The IDF image supplies the Xtensa compiler and esptool. The firmware supports Sunton display, touch, read-only SD access, serial input and screenshots; it detects Greg's DOS/English EOB1 and loads its engine data. Greg observed the intro or title, character generation and a steady panel in a brief check, and later confirmed a save, hard power cycle and successful load. Sustained physical stability remains unverified. Image-specific evidence and limits are below.

The connected PCB is marked `ESP32-8048S050`; runtime probes confirmed 16 MB flash, 8 MiB octal PSRAM and a GT911 touch controller. The module suffix and the meaning of its `TF1 V1.2` marking are not confirmed. The default partition table is only a build baseline, not a product partition layout.

For limited local detection troubleshooting, Greg may place a GOG copy under `local/games/`. `/local/` is git-ignored and excluded from the build-manifest source-tree hash; it is not a build input. Inspect only file names, sizes, and MD5s needed for detection. Never stage, commit, publish, upload, modify, or include these files in ScummVM source, build inputs, firmware, or CI. The original SD card remains read-only.

## Issue workflow

The [tracking issue](https://github.com/gregose/esp-of-the-beholder/issues/22) is the roadmap; its linked issues carry priorities, scope and done-when criteria. File one issue per change with the problem, scope and acceptance criteria; apply relevant existing labels such as `documentation`, `sunton`, `audio`, `input`, `testing` or `tooling`. Reference the issue in the branch, commits and PR; use `Closes #N` in the PR when its merge should close the completed issue. Greg reviews and merges PRs. Record tested revision and image hash, commands, logs, screenshots and unverified behavior in the PR and this guide; keep the issue focused on scope, acceptance criteria, and links to the work. Never publish user game files or raw captures containing sensitive data.

## Feature guides

- [Browser installer](#browser-installer) (#86): Waveshare field guide, CI artifacts, Pages deployment and device checks.
- [Boot splash and game selector](boot-ux.md) (#71): no boot colour bars, splash with build info, EOB1/EOB2 selector, asset spec and converter, continuation/quit semantics and the hands-on check.
- [Periodic Game auto save](#periodic-game-auto-save-68) (#68): independent game preference, timer, retry and save safety.
- [Selector last-save continuation](#selector-last-save-continuation-71) (#71): independent tap/hold decision and tracking of manual saves and autosaves.
- [Native EOB touch keyboard](touch-keyboard.md) (#9): architecture, activation switches, text-entry touch mode, host tests, firmware evidence, shared screenshot tooling, device verification plan and unverified items.

### Browser installer

The [ESP of the Beholder installer](https://www.nullmethod.com/esp-of-the-beholder/) and [Field guide](https://www.nullmethod.com/esp-of-the-beholder/#guide) are for **Waveshare ESP32-P4-WIFI6-Touch-LCD-5** only. Pages is public even while the repository is private. The Pages API confirmed Actions mode and HTTPS enforcement at setup, but the signed-out site returned 404 before the first deployment. A successful local build is not evidence that the URL is live or that Web Serial works on the board.

**Test a private build.** While signed in, open a successful [Build firmware](https://github.com/gregose/esp-of-the-beholder/actions/workflows/firmware.yml) run for a trusted commit on `main` or a `ci/*` test branch. Under **Artifacts**, download `esp-of-the-beholder-<commit>-<attempt>`. In desktop Chrome or Edge, click **Choose firmware ZIP** and select the original Actions ZIP without extracting it. The browser reads the ZIP locally, without uploading it or requesting GitHub credentials. If rejected, retry with a fresh download. **Builds** identifies the selected firmware, not the installed app. Check the board model and choose **Update** to keep saves or **First-time install** to erase them.

**Connect handheld** stays disabled until you select an installation type. Keyboard focus alone doesn’t select it. Connecting never starts a write. Once the checks pass, **Update firmware** is ready without a checkbox, including on an app-only retry. Only **First-time install** asks for erase confirmation. Before writing, **Back** disconnects the device and clears the selection and erase consent. Select a mode again to reopen the port picker, or use **Back** from the installation choices to return to the ZIP picker. **Back** is unavailable during active operations. After an interrupted update, keep the tab open. Click **Reconnect for app-only retry** and select the same handheld. The installer retains the original app and won’t accept a different board.

**Playing on the handheld.** On **Choose Your Quest**, tap a game to continue or hold it for the title screen. Use **Camp > Preferences > Movement** to switch between **Arrows** and **Swipe pad**, and **Camp > Preferences > Volume** to adjust sound. Tap the compass for the map and **Back** to return. Before changing power or USB connections, use **Camp > Game Options > Save Game** and wait for the save to finish. **Camp > Preferences > Game auto save** controls periodic saves, not whether the game continues from a manual save.

**ZIP checks.** `web/installer_zip.js` accepts a single unencrypted ZIP32 archive with stored or DEFLATE entries, at most 40 MB compressed and expanded, 64 entries and a 64 KiB directory. The installer checks names, headers, sizes and data descriptors before reading the contents of only `latest.json`, `firmware/<commit>/manifest.json`, `app.bin` and `install.bin` in that revision. It checks their CRCs, limits each JSON file to 8 KiB, verifies the manifest SHA-256 and validates both payloads before enabling USB. It never runs code from the ZIP. Unexpected folders, multiple revisions, duplicate entries, links, ZIP64 and other layouts are unsupported. Internal hashes detect corruption, not provenance. To check the manifest independently against the trusted run summary, set `ZIP` to the downloaded file path and run `unzip -p "$ZIP" 'firmware/*/manifest.json' | shasum -a 256` on macOS or use `sha256sum` on Linux.

**Source and licenses.** Under **Builds**, **Source & licenses on GitHub** links to the repository, or to the exact commit once a build is loaded. Private revisions require repository access. The extracted installer includes `install.txt`, `GPL.txt`, `firmware-notices.txt` and `licenses.txt` for offline use.

**Offline alternative.** To run the bundled installer instead of using the ZIP picker, extract a trusted artifact into an empty directory. Run `python3 -m http.server 8000 --bind 127.0.0.1` inside the **extracted installer only** and visit <http://127.0.0.1:8000/>. This copy loads its bundled build without a file picker. Compare `latest.json`'s `sha256` with the run summary. Stop the server with Ctrl+C. Do not serve a checkout. Opening `index.html` directly will not work.

**Build and verify locally.** Follow [the pinned SBX instructions](#1-prepare-an-isolated-sbx) with a fresh sandbox and an empty `dist/installer-source/`. Use a committed revision with a clean index. The host export uses only tracked inputs; it avoids a pre-existing working-tree encoding difference in the unused Windows installer file and preserves existing `build/` and `dist/` board artifacts. Use a fixed path inside SBX because the app embeds some compiler paths. Do not copy local data, captures or old build directories. The web step also needs Node 24.19.0 and npm, absent from the IDF image; the SBX-only wheel below supplies them. CI uses the official setup-node action.

```sh
git diff --cached --quiet HEAD && git checkout-index --all --prefix="$PWD/dist/installer-source/"
sbx exec -w "$PWD" -e PROJECT_SOURCE_REV="$(git rev-parse HEAD)" \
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

`WEB_INSTALLER=1` requires explicit Waveshare debug. It omits the bootloader timestamp so the boot region is comparable and sets the IDF app version to `installer1-` plus 16 commit digits. It does not change the local defaults. The installer accepts the previous private prefix `torchgate1-` in a selected image with the same save format. It does not identify the firmware already on the board.

`tools.package_installer` requires the build's matching source tree, clean vendor metadata, component inputs, manifest, binary partition table, merged and standalone images, web assets, npm lock and IDF installation. It runs `npm ci --ignore-scripts` in `dist/web-tools`, bundles the browser dependencies locally and runs the JS tests against the staged files. Use a fresh export for each build: existing staging directories are deliberately refused. Under `/tmp/firmware-build/dist/`, `guide/` contains only the illustrated site, browser license text and a firmware-free channel pointer; `installer/` also includes revision-scoped payloads, manifest, installation and license information. For a local picker test, serve only `guide/` and select `web-tools/installer.zip`. This fixture mirrors the Actions upload root and is not uploaded; Actions packages `installer/` directly. The packager refuses unexpected files, links, common credential markers, host paths and oversized sites. These checks are not a substitute for reviewing changes to code, dependencies, artwork and the published file list.

**Installer artwork.** Both sites serve the carved panel from the same origin. `web/dungeon.png` is the dithered version of `web/gate.jpg`; only the PNG ships. `stone.png`, `iron.png`, `panel.svg` and the two WOFF2 fonts are also local. `web/torches.js` animates the visible header flames and occasionally glints one fully visible ruby or chest clasp. Scroll the panel out of view or hide the tab to stop both effects. Reduced motion or unavailable canvas leaves the artwork static. If the artwork or lettering is missing, check the project subpath and serve the entire staged directory. When changing assets, update the explicit file list in `tools/package_installer.py` and the package checks in `web/test.js`. Keep font notices in `web/fonts-OFL.txt`.

**Successful flash.** In either mode the chest opens only after the device checksum matches, the expected build reports display, touch, LittleFS, game discovery and selector startup, and USB closes. A verified write alone, a revision without selector evidence, or an error does not open it. Follow the status text rather than inferring failure from a missing animation. The violet, blue and gold sparks pause when the chest is offscreen or the tab is hidden. Reduced motion shows the open chest without animation. **Start over** or reloading ends the effect; the automatic board restart does not. Check both modes with simulated serial responses, including a lost acknowledgment, checksum mismatch, incomplete startup and failed USB close.

**Browser checks.** Without opening a serial port, try an invalid ZIP, a valid ZIP, both modes, **Back** and the same ZIP again. Check that the selected revision and source link reset and no mode is preselected. At laptop heights (including 1366×768 and 1440×800), tall desktop and phone widths, check the full model, upper-port cue, keyboard focus, navigation links and unsupported-browser message. The artwork, frame and progress row should stay fixed as the controls change, without a scrollbar inside the panel. With simulated USB, check that **Update** waits for a click, only **First-time install** asks for erase consent and **Back** clears it. Neither **Back** nor a new selection should be available during a write, and an interrupted update must remain locked to its original board and app. A simulated run is not hardware acceptance.

**P4 security check.** Both modes check the [ROM security response](https://docs.espressif.com/projects/esptool/en/latest/esp32p4/advanced-topics/serial-protocol.html#commands) before loading the RAM stub. The installer requires chip type 18, normal download mode, zero security flags, a zero flash encryption counter and zero purposes for [KEY0 through KEY5 on P4 revision 3](https://github.com/espressif/esp-idf/blob/v6.1.1/components/efuse/esp32p4/esp_efuse_table_v3.0.csv#L210-L221). The protocol carries seven purpose bytes. Like [Espressif’s esptool](https://github.com/espressif/esptool/blob/v5.6.0/esptool/cmds.py#L2749-L2756), the installer interprets only entries through `EFUSE_MAX_KEY` (5 on this target). The seventh byte must be present and well formed, but has no corresponding P4 key block. Its value alone does not establish any protection state. If blocked, report the on-screen reason, not a serial dump or device identifier. Don’t change eFuses or switch to first-time install to work around the check.

**Serial speed.** Both modes start at 115200 baud for ROM sync, identification, RAM upload and the stub’s `OHAI` greeting. Only then does the installer ask the stub for 921600 baud. It requires a successful `CHANGE_BAUDRATE` reply at the old speed before changing the host port. The fallback speeds are 460800, 230400 and finally 115200, which needs no switch. The installer keeps the checked link open through verification. Startup after a verified write reopens at the app’s 230400 baud; that is not a flash-speed attempt.

**No-write USB diagnostics.** Wait for any previous operation to finish, save your game and close other tabs or apps using the port. In desktop Chrome or Edge, append `?debug=1` to the installer URL before any `#` fragment. For a private build, use **Choose firmware ZIP**. Select **Update > Connect handheld** and choose the ESP32-P4 on **USB TO UART**. Connecting can restart the handheld. Once the checks finish or fail, click **Copy trace**, then **Back** to disconnect if still connected. Do not click **Update firmware** for this check. **Show USB trace** reveals the same text; if clipboard access is blocked, the installer selects it for manual copying. The latest attempt stays in this tab until a new connection or reload. Without `?debug=1` the trace is off.

**Reading the trace.** `web/serial_trace.js` records the ROM rate, requested rate and configured port rate, not a measured wire speed. “Configured none” means the port isn’t open. Timings are milliseconds per attempt and per stage. The trace separates each RAM block acknowledgment, `MEM_END` (start execution), `OHAI` (stub greeting), “Baud ACK” (stub accepts the switch), “Host baud” (browser changes the rate) and the first fresh security response at the new rate. Check the last stage reached, not just the SYNC retries: a timeout before any of eight replies can precede a successful connection. Repeated SYNC failures are grouped; an ellipsis omits intermediate groups.

The trace uses fixed error categories, not raw messages, serial logs, device IDs, filenames, firmware contents or credentials. Nothing is uploaded. Only a separately authorized write adds acknowledged compressed bytes, elapsed transfer time, average throughput and verification outcome. Successful preflight alone cannot establish sustained throughput.

**Why start at 115200?** The [pinned P4 stub](https://github.com/espressif/esp-flasher-stub/blob/v1.2.2/src/main.c) changes clocks and reprograms the UART before `OHAI`. It uses the [ROM’s stored baud rate](https://github.com/espressif/esp-stub-lib/blob/d61983fa4d1f66b9c088608c1f702ad877121279/src/uart.c), defaulting to 115200 only when that value is unavailable or nonpositive. A successful high-speed ROM sync does not prove that the greeting will arrive at that rate. Like Python esptool, the installer waits for the stub before switching. Chromium Web Serial normally has to close and reopen the port, which can reset the board. Instead of relying on [esptool-js 0.7.1’s legacy register probe](https://github.com/espressif/esptool-js/blob/v0.7.1/src/esploader.ts), the installer requires a fresh P4 security response with the stub’s two-byte status, then rechecks the original identity and 32 MB flash.

**Connection fallback.** Only a failed high-speed reopen or a specific [esptool-js framing or receive timeout error](https://github.com/espressif/esptool-js/blob/v0.7.1/src/webserial.ts) from the baud request through flash setup can trigger the next speed. Each attempt starts over at 115200 on the selected port with a fresh transport and loader, up to seven ROM reset sequences, and the same chip, security, identity, [P4 flash-power](https://github.com/espressif/esptool-js/blob/v0.7.1/src/targets/esp32p4.ts), stub and capacity checks. A startup failure at 115200, explicit command rejection, access denial, unexpected ROM reply after reopening, unsafe or malformed response, or changed device stops the operation. The **Update** partition check, final board recheck, writing and verification never trigger speed fallback. Flash blocks are sent once, even if an acknowledgment is lost.

**SPI flash ID.** Both modes require a running stub, 16 KiB write block, unchanged device identity and detected 32 MB capacity before configuration and again before writing. In [esptool-js 0.7.1](https://github.com/espressif/esptool-js/blob/v0.7.1/src/esploader.ts), `readFlashId()` clocks 24 bits but `readPacket()` returns a signed 32-bit `SPI_W0` value. The installer checks the stub status and register range before extracting the three low bytes, matching [ESP-IDF’s RDID length](https://github.com/espressif/esp-idf/blob/v6.1.1/components/spi_flash/memspi_host_driver.c#L93-L101) and [P4 byte copy](https://github.com/espressif/esp-idf/blob/v6.1.1/components/esp_hal_mspi/esp32p4/include/hal/spimem_flash_ll.h#L393-L408). Bits 16–23 select the density, as in `detectFlashSize()`. A nonzero fourth byte is outside the transfer, not evidence of a particular density. For such a result the installer requires a [second matching ID](https://github.com/espressif/esp-idf/blob/v6.1.1/components/spi_flash/esp_flash_api.c#L466-L473) from the same board. Disagreement in any of the three bytes stops the operation.

**SPI probe recovery.** Only an unresponsive ID or invalid manufacturer during initial preflight can trigger one input drain, [default-pin SPI attach](https://docs.espressif.com/projects/esptool/en/latest/esp32p4/advanced-topics/serial-protocol.html#spi-attach-command) and [volatile flash reset](https://github.com/espressif/esptool/blob/v5.6.0/esptool/cmds.py#L2185-L2197) (`0x66`, `0x99`, wait at least 1 ms). The installer rechecks identity and requests a fresh ID. A second invalid ID, malformed word, unknown density or unsupported capacity stops the operation. A serial framing failure ends that connection attempt as described above. The final check before writing never attempts recovery. If blocked, report the complete on-screen error including the RDID register value(s) and baud when shown, not a serial log or board identifier. Never force a flash size or switch modes to bypass a failed check.

**Update assumes a compatible prior installation.** Save before connecting: USB can restart the board. **Update** and every retry ask the RAM stub for the checksum of exactly `0xc00` bytes at `0x8000`, including partition table padding. Only a 16-byte checksum comes back, not the table. The installer does not inspect the installed bootloader, app, `kyra.dat`, saves or microSD. A matching table cannot establish compatibility or tell whether the selected build is already installed. If unsure about compatibility, stop before writing. **Update** writes only the factory app at `0x10000`; even rounding up to a 16 KiB block must not reach past `0xc10000`. Settings, engine data and saves stay in place.

**Table reference and failures.** The expected MD5 in `web/firmware.js` comes from the canonical Waveshare table generated by ESP-IDF v6.1.1, not the selected ZIP or a connected board. In SBX, verify `build/partition_table/partition-table.bin` is exactly 3,072 bytes and its `sha256sum` matches `LAYOUT` before using `md5sum` on the same file. The packaged installer checks both pins against the merged image. A missing or invalid reply means the installer could not establish the layout; check USB and reconnect. “Partition table differs” means the board returned a different checksum. Stop and investigate the layout, not the cable. Neither result permits a write. Never switch to **First-time install** to bypass the check.

**First-time install erases onboard saves and settings.** It works on a blank device, so it checks the partition table, bootloader, app and `kyra.dat` in the selected full image, not an existing installation. Each connection starts with one unchecked erase confirmation. Checking it enables **Erase saves & install**; only clicking that button starts the write. The merged image starts at `0x0`, including the bootloader at `0x2000` and LittleFS at `0xc10000`. Neither mode writes the microSD.

**Progress and verification.** Before writing, check the connected speed beside the chip revision. The meter shows the open port’s configured baud rate, marks 460800, 230400 and 115200 as fallback speeds and tracks compressed bytes acknowledged by the stub. Average KiB/s and time remaining apply to that transfer only. After three seconds without progress the meter indicates it is waiting for the board. Keep USB connected through verification and restart. The installer checks the selected payload’s SHA-256 locally. After writing, `web/device.js` uses `esptool-js`’s `flashMd5sum` (`SPI_FLASH_MD5`) over exactly the uncompressed image range and compares the 16-byte result with the local MD5. This checks transfer integrity, not the origin of the build. There is no bulk readback. A missing, malformed or different checksum leaves the write unverified and stops automatic restart. Do not assume a timeout means the write failed.

**Evidence.** On the physical Waveshare, an earlier browser installer timed out during full readback of `24b7ac1dc9ed`. A separate host `esptool verify-flash` digest comparison matched the original 21,037,056-byte image at `0x0`. Startup logs then confirmed the expected revision, display and touch initialization, LittleFS, read-only SD and both selector entries. A later browser First-time install succeeded, but Update stopped during the raw partition table transfer before comparing the layout. That error alone did not identify which serial packet failed or indicate a layout mismatch.

With the original `24b7ac1dc9ed` Actions ZIP, Chromium in SBX exercised the pinned serial transport against a simulated board. The previous installer reproduced the reported **malformed 24-bit ID** error at 115200 baud with simulated register words `0xff1940c8` and `0x011940c8`. Both contain the same three-byte ID. The corrected installer accepted them without reattaching SPI, but blocked differing IDs, missing or failed register status, persistent no-response values, changed identity, unsupported capacity and missing or mismatched table checksums. Update checked the table before the button click, then wrote and checked 4,535,856 app bytes. First-time install skipped the installed layout check and verified all 21,037,056 bytes after erase consent. Neither mode requested raw flash data. A subsequent physical Update reached the write at 115200; the earlier raw register value is unknown.

**Speed checks.** A physical **Update** succeeded at 115200 after fallback. With the previous high-speed ROM startup, the handheld passed ROM checks at every rate but returned an invalid packet head (`0x0`) during the RAM stub stage at 921600, 460800 and 230400. The first SYNC timeout occurred at 115200 too. The older trace cannot distinguish the final RAM acknowledgment from `MEM_END`, `OHAI` or the subsequent interface check. Neither a stale ROM baud value nor an adapter speed limit is established.

With browser installer `fc47cec4f7b` (2026-12-21), the physical Waveshare passed **Update** preflight at 921600 baud without fallback. The stub greeted at 115200, acknowledged the speed change and answered the fresh security query after Web Serial reopened at 921600. Link setup took 1,699 ms, including one initial SYNC timeout. The installed partition table check then passed. In the same run, the stub acknowledged all 2,053,621 compressed app bytes in 33.461 seconds (59.9 KiB/s average). The trace ends at the last acknowledgment; it does not confirm the on-device checksum or startup.

In SBX Chromium, a simulated corrupt greeting reproduced the earlier fallback pattern. The staged installer distinguished final-block, `MEM_END` and greeting failures, recovered from a missing baud acknowledgment, silent or noisy link and unsupported port speed, and stopped on a negative acknowledgment, unexpected ROM reply, changed identity, security block, wrong capacity or failed partition check. Simulated transfers verified both modes at 921600 and **Update** at 230400. A lost write acknowledgment and a verification mismatch triggered no replay or speed change.

**CI and owner gates.** `.github/workflows/firmware.yml` runs read-only host tests, the pinned IDF build and package checks on PRs and every main push. PRs upload nothing. To build a private installer before merge, push a trusted commit to a single-level `ci/*` branch, for example `git push origin HEAD:refs/heads/ci/86-firmware`. Use a new branch name if the push would not fast-forward. Test pushes never stage or deploy Pages and are skipped in public repositories. Only push builds where both the event and `tools.installer_delivery` confirm private visibility retain the installer for 30 days. No release, tag or separate source archive is needed.

The pinned ESP-IDF image is Linux ARM64. Keep the build on `ubuntu-24.04-arm`; on an x86 runner the container can exit before checkout. If already installed in SBX, run `actionlint .github/workflows/firmware.yml` locally. CI resolves the pinned actions, image and Node version and the locked IDF and npm dependencies. The deploy job uses `curl` only to recheck GitHub metadata, not to download tools. Use the official `github/gh-actions-lock` generator to regenerate `.github/workflows/actions.lock` after renaming a workflow file or changing actions and `gh actions-lock --no-fix` to check it, only with owner-authorized CLI access. Never hand-edit the lock. Review transitive action pins, npm integrity and licenses, tool and image digests and any component lock changes.

Protect `main` with required review, restrict the `github-pages` environment to `main` and require approval for the first deployment. Keep Pages set to Actions with HTTPS enforced. Only protected, current main may stage Pages. The serialized deploy job does not check out or execute project code; it needs `contents: read` to recheck the head, and `pages: write` and `id-token: write` to deploy. Check skipped jobs, branch protection, environment approvals, Pages permissions and the HTTPS certificate if the site is missing. Do not change visibility to diagnose setup.

**Later public distribution.** Before making the repository public, review existing Actions artifacts, logs and history for unintended exposure and remove or let private artifacts expire. Review corresponding source, redistribution terms, licenses and installation information first. Only after public access is confirmed, set the repository variable `PUBLISH_PUBLIC_FIRMWARE=true` and push a reviewed change to main. Otherwise Pages gets the static site only. The workflow checks public visibility and anonymous access to the exact commit and matching build, notice and vendored source files. A failure stops publication; the last deployment remains live. An enabled public build serves `latest.json`, `firmware/<commit>/manifest.json`, `app.bin` and `install.bin` from the same project subpath, never release redirects. Verify both downloads and the adjacent exact source link while signed out. Each tab pins a revision; if its files have disappeared, reload before starting a new operation. Retain the last proven package privately before replacing a deployment. Disabling the variable requires a new successful main deployment to replace the site; it cannot recall downloaded files.

**Browser hardware acceptance is outstanding.** Use a dedicated test board, not a personal unit. Save before changing USB power. Confirm the exact model. With the buttons on top, use the upper USB-C port (USB TO UART), farthest from the power LED. The lower port is USB OTG ([Waveshare diagram](https://docs.waveshare.com/ESP32-P4-WIFI6-Touch-LCD-5#hardware-description), labels 14, 15 and 17). The companion C6, other chips, unsupported security state, revisions outside v3.0–3.99 and non-32 MB flash must not write. Check the port picker, cancellation and loss of USB during the table check. On disposable hardware confirm the separate erase acknowledgment and explicit install button. The P4 stub must accept 32 MB SPI parameters because LittleFS crosses the 16 MiB address boundary.

For both modes confirm the browser checksum, reset, reported revision, selector, display, touch and sound separately. For Update, create a neutral save and change a setting first. Confirm the app-only write and check both survive reboot. Test an interrupted update on disposable hardware: keep the tab open and reconnect the same device for a confirmed, cached app-only retry. If the retry cannot proceed, stop and consult the [host app-only recovery checks](#app-only-flash-when-preserving-saves) with the **Waveshare** offsets and chip, not the Sunton example. Never switch to a merged image to recover saves.

### Muted battery estimate (#66)

Greg selected the always-visible right-border indicator with no hardware
modification. The explicit Waveshare defaults enable
`CONFIG_BEHOLDER_BATTERY_STATUS`; the Kconfig default is off and Sunton rejects
enabling it. Disable it with `# CONFIG_BEHOLDER_BATTERY_STATUS is not set` in
the selected defaults before a fresh build. No STAT GPIO or charger controls
are implemented.

The board reads existing GPIO20 / ADC1 channel 4 through curve-fitting
calibration (`BAT` through R12 200 kΩ / R15 100 kΩ, ratio 3).
A priority-1 task averages 16 reads every
`CONFIG_BEHOLDER_BATTERY_SAMPLE_MS` (2000 ms default, 500–10000 range).
The first five good windows seed the filter from their median; afterward
the IIR time constant is approximately 30 s. Any ADC/calibration failure,
voltage outside 2500–4450 mV, or within-window spread above 300 mV produces
unknown, with explicit transition/error logs. Recovery needs five good
windows. There are no heap walks in sampling or gameplay polling.

These thresholds are **provisional voltage levels, not percentage/SOC**:

| Icon | Filtered battery voltage | Meaning |
| --- | --- | --- |
| Four muted sage bars | ≥3950 mV | High voltage estimate, **not full** |
| Three bars | 3800–3949 mV | Upper voltage estimate |
| Two bars | 3680–3799 mV | Middle voltage estimate |
| One bar | 3550–3679 mV | Lower voltage estimate |
| Short reserve sliver | 3400–3549 mV | Low estimate; shape differs from one bar |
| Empty battery with `!` | <3400 mV within the plausible range | Critical advisory; save when convenient |
| Empty battery with `?` | Startup, invalid/unstable read, recovery | Voltage level unavailable |

Downward crossings apply immediately to the filtered value. An upward
crossing requires 40 mV hysteresis and 60 s above the next threshold,
then advances one level. The outline is static dim pewter, bars are
desaturated sage, and all symbols remain muted: no flashing, red alert,
automatic saving or shutdown. `CONFIG_BEHOLDER_BATTERY_CAL_OFFSET_MV`
is a signed battery-voltage correction (default 0, range ±200 mV);
change it only after meter comparison.

Glyph spacing (#66 follow-up): every interior mark keeps clear
background inside the outline. Bars are 6×9 pixels with 2-pixel gaps
and 3 pixels from the outline; the reserve sliver is the bottom 6×3 of
the first bar slot; `!` and `?` use 2-pixel strokes at least 2 pixels
from the outline. `tests/test_battery_status.py` asserts that moat for
every level from raster output. The revised state matrix is rendered
from the production compositor pixels; the future bolt is drawn to the
same rule but is not firmware.

**Physical state → displayed state (stock versus future STAT):**

| Physical condition | Stock board, implemented now | Future electrically validated STAT input only |
| --- | --- | --- |
| Battery powering the board, USB disconnected | Estimated bars / sliver / `!` from voltage | Same if STAT is high; unpowered STAT behavior requires validation |
| USB attached, battery charging | Same voltage icons; charging raises voltage optimistically | Stable STAT low could show a muted bolt replacing bars |
| USB attached, charging ended | Same voltage icons, not “full” | STAT high remains the same ambiguous estimated icon |
| USB attached, no battery | Could show high bars, low level, or `?`; presence cannot be inferred. Greg observed four bars (displayed result only; voltage not logged) | Behavior undocumented; no “no battery” claim |
| Charger fault/stopped | Same voltage icons or `?`; **not a fault detector** | STAT behavior undocumented; cannot diagnose fault |
| Failed/unstable voltage read | `?` | `?`; no charging claim from an invalid/unvalidated input |

The future bolt is a comparison only: it is not in firmware. STAT high
cannot distinguish battery use, USB charge-ended, no battery or fault;
voltage cannot recover that missing distinction. Neither path supports
precise percentage or time remaining. Battery label/chemistry, meter
calibration, on-battery thresholds, and charger/no-battery behavior remain
unverified; the stated 2000 mAh capacity does not establish them.

**Composition and title coverage.** A 48×28 logical-pixel footprint
(45×21 lit glyph: 3-pixel outline plus terminal) sits at y=16, centered in the right black border when
at least 56 pixels are available. The board never rescales the source
to make room or draws over game art. Full-panel ScummVM overlays and
surfaces without sufficient right margin hide it; returning to a
letterboxed game restores it. This is shared by EOB and Kyra without
engine/Camp/font/palette edits. Each destination buffer tracks its own
decoration; invalidation, swaps and geometry changes repaint or remove
it before rotation. Idle-game changes request a board-owned present
through `board_display_needs_present()`. The icon task never touches
framebuffers, audio, SD or saves.

**Verification loop.** In the pinned SBX, run
`python -m unittest discover -s tests -p 'test_battery_status.py' -v`
and the existing scanout/rotation tests, then a fresh debug Waveshare build.
The pure-C tests cover threshold boundaries, median startup, recovery,
noise rejection, asymmetric hysteresis, alternating buffers, unchanged
frames, invalidation, rotation and authoritative full-panel overlays.
Also build disabled Waveshare and normal Sunton configurations;
enabling the option on Sunton must fail configuration.

For the exclusively assigned ESP32-P4, identify the chip and compare the
installed partition table before a save-preserving app-only flash
(documented below). Capture boot logs, load an existing save without
overwriting it, capture a gameplay frame with `tools.host_device
screenshot`, and CRC-decode in SBX using `tools.decode_screenshot`.
One brief movement/menu check suffices; no long discharge test.
Greg must assess physical legibility/distraction, any unplug/replug
comparison, cell-label information and meter calibration. Screenshots
prove framebuffer composition, not panel stability. EOB2/Kyrandia
hardware execution is not established by shared rendering or host tests.

**Troubleshooting.** `waveshare-battery` logs identify initial sampling,
level transitions and invalid/recovered windows. Persistent `?` means
check ADC initialization/calibration errors and the schematic divider,
not replace it with a fake level. High bars on USB/no battery are an
explicit sensing limitation: Greg observed four bars on USB-only power
with the battery disconnected. Only the displayed icon was observed, not a
measured BAT voltage or STAT level. The likely cause is that the
charger output holds the BAT node near its regulation voltage, but that
is inferred. ETA6098 V1.1 lists no-battery detection on p.1, but p.3
defines STAT only for charging (low) and termination (high-Z), so the
STAT mod is not known to fix this case. No icon on a full-panel overlay or a
source with insufficient right margin is intentional. Do not add
STAT wiring or USB-sense circuitry while investigating this stock path.

**Observed limitation: USB plug/unplug restarts the board (#67).**
With a battery on J2, Greg observed a restart on each USB connect and
disconnect in his test, including with a power-only wall charger. The
electrical cause is inferred, not measured. The inferred mechanism is
the power path in [schematic page 1](https://raw.githubusercontent.com/waveshareteam/ESP32-P4-WIFI6-Touch-LCD-5/8f7f3fc60c31701c4382f3adf60da64c1ed06dd1/hardware/schematic/ESP32-P4-WIFI6-Touch-LCD-5-Schematic.pdf).
Q5 (BSS138, gate from
`VCC'_5V` through R67) holds the U17 SCT12A0 boost `EN` low whenever USB
is present. While the boost is disabled, `Boost_5V` is only the battery
through the converter's body diode; the resulting voltage may be below
the MP1658 (U2, `Core_5V` → `ESP_3V3`) undervoltage lockout threshold.

On unplug, the boost cannot start until `VCC'_5V` falls below Q5's
threshold, then must soft-start. On plug-in, Q5 can disable it before
USB is high enough to carry the rail. Either transition might interrupt
`ESP_3V3`; the timing and rail voltages have not been measured. Both
Type-C ports feed `VCC'_5V`, so their power-path behavior is expected to
be similar, but host serial control signals could differ.

No firmware or sdkconfig change is known to avoid it. In Greg's
plug/unplug test (six transitions on one unidentified Type-C port,
including a power-only wall charger), a temporary reset-history
diagnostic recorded six `POWERON` boots (ROM reason 1) and none
reported `BROWNOUT`, watchdog or panic. The wall-charger reproduction
shows a computer's DTR/RTS is not required for the problem. The records
had no timestamps, so mapping them to individual transitions is an
inference; `POWERON` does not rule out a supply-voltage dip or prove a
full `ESP_3V3` collapse, and no rail voltages were measured. The
diagnostic was removed after the test; see the
[#67 evidence comment](https://github.com/gregose/esp-of-the-beholder/issues/67#issuecomment-7249566664).
Brownout settings remain at their defaults; do not disable protection
or modify the hardware as a workaround. Greg chose autosave and
resume-on-boot (#68, the original design; now the separate periodic autosave
and selector continuation guides below) as a separately tracked mitigation,
not a way to prevent the
electrical reset.

**Icon-spacing device check (2026-11-28).** The spacing fix was
app-only flashed in debug revision
`5c236f000e5387949114aa6be827d05bba309fe3` (which also carried the
since-removed diagnostic). An existing save was loaded without
overwriting it, and a CRC-validated gameplay capture showed the revised
icon with clear background between the outline and the bars. The
removal-only change after it was rebuilt but not reflashed.

**Bounded device evidence (2026-11-28).** Debug firmware at
`a43b39ec5903b90570c098709b8b1ed6d6eaed6e` built in the pinned SBX.
The 4,356,608-byte app SHA-256 was
`69ccf97b8f7318f00e7759ad330464dec28e1f8aa2206404733a009f229c916b`.
The exclusively assigned USB-UART port was identified as ESP32-P4
revision v3.2 with host esptool 5.6.0 (the system esptool 4.7.0 did
not identify it reliably). The installed 0x8000 partition sector
matched the P4 table and erased padding. Only the app at 0x10000 was
written and digest-verified at 115200 baud; erase ended at 0x438000,
well before LittleFS at 0xc10000. High-baud read attempts were corrupt;
no reliable rollback-app backup was acquired, and no layout/NVS/LittleFS
write was performed.

Boot logs identified that revision, mounted LittleFS and read-only SD,
passed `kyra.dat` checksum, and restored the same volume level 6/10
observed immediately before flashing (the older level-8 assumption was
not current). GPIO20 sampling initialized and transitioned from unknown
to four bars at about 10 s with filtered voltage 4089 mV. This is a
USB-attached voltage observation, **not** proof of SOC or charge completion.
A preserved existing save loaded, an injected left turn and Camp entry/exit
worked without saving, and CRC-validated 1280×720 captures showed the
static muted right-border icon in gameplay and the unchanged Camp menu.
Early boot display windows recorded zero frame-sync timeouts; the
check does not establish sustained performance or physical-panel stability.

Normal Sunton and disabled-P4 builds succeeded, with battery sampler/
renderer symbols absent; forced Sunton enablement failed with the
explicit unsupported-sensor error. Battery, scanout, rotation and build-tool
tests passed. Device low/critical/error states, unplugged calibration,
full-screen ScummVM overlay execution, EOB2/Kyrandia execution, physical
legibility and audio listening remain unverified; host tests cover
classifier and composed-buffer behavior, not those physical checks.
Local ignored evidence is in `captures/battery66-*`; the state-matrix
artwork is labelled a design rendering, not running firmware.

## 1. Prepare an isolated SBX

Use your session's worktree, never the primary checkout. Keep Git operations on the host. SBX is the `sbx` CLI connected to its own local `sandboxd` daemon; it is not the host Docker CLI/runtime, Colima, Docker Desktop, or `docker compose`. Never invoke those alternatives. If SBX fails, stop and report instead of switching runtimes. Check `sbx daemon status`; if stopped, start it with `sbx daemon start`. Ask Greg before widening SBX network policy.

The following creates a separate local sandbox with only this worktree mounted at the same absolute path, no shared skills, no static MCP servers, and blank GitHub/MCP forwarding variables. Replace the example with a unique sandbox name for this worktree:

Use the `sbx` CLI and its managed daemon only. If that daemon is not running, start it with `sbx daemon start`; do not use the host `docker` CLI, Docker Desktop, Docker Compose, or Colima. If `sbx` fails, stop and report its exact error rather than substituting another runtime.

```sh
SBX=esp-beholder-my-worktree
sbx create --name "$SBX" --skills off --static-mcp none \
  --env GH_TOKEN= --env MCP_GATEWAY_URL= --env MCP_SENTINEL_TOKEN_NAME= \
  --template 'docker.io/espressif/idf:v6.1.1@sha256:4cdef32c405221e80ef70e7b00f2ae38231f9c269aec2fb96dc56de7acbe3a9d' \
  shell "$PWD"
sbx exec -w "$PWD" "$SBX" bash -lc \
  'set -eu
   source "$IDF_PATH/export.sh" >/dev/null 2>&1
   idf.py --version; xtensa-esp32s3-elf-gcc --version | head -1
   printf "worktree=%s\n" "$PWD"
   findmnt -rn -o TARGET,SOURCE,FSTYPE | grep " host\\["
   test "${GH_TOKEN+x}" = x && test -z "$GH_TOKEN"
   test "${MCP_GATEWAY_URL+x}" = x && test -z "$MCP_GATEWAY_URL"
   test "${MCP_SENTINEL_TOKEN_NAME+x}" = x && test -z "$MCP_SENTINEL_TOKEN_NAME"
   echo "Forwarding variables are empty."'
```

Verify the single host-backed mount is this worktree, the three values are empty, and IDF is v6.1.1 before continuing. Source the image's `$IDF_PATH/export.sh` **inside every SBX execution**. SDK, dependencies, and caches remain in SBX. If downloads are blocked, inspect `sbx policy log "$SBX"`; ask before widening network policy. Do not use RFC2217 without separate approval. When finished, confirm `$SBX` is the temporary sandbox this session created; remove only that sandbox with `sbx rm "$SBX"` (or `sbx rm --force "$SBX"` to skip confirmation). Never remove another session's sandbox.

## 2. Build and test in SBX

ScummVM source is vendored at `third_party/scummvm` and the lock records its repository, tag, commit, vendor prefix, and pristine upstream tree. Normal builds use that checkout directly and do not fetch upstream or apply patches. Build outputs belong under the ignored project `build/` directory, never in the vendor tree. See [ScummVM development](scummvm.md) for direct vendor edits, downstream-change records, provenance, and subtree updates.

Commit the implementation first so the embedded source revision identifies the tested firmware. The external worktree Git metadata is not mounted, so pass the revision and ScummVM dirty-path list from the host:

```sh
REV=$(git rev-parse HEAD)
PROJECT_VENDOR_DIRTY_PATHS_JSON="$(git status --porcelain --untracked-files=all -- third_party/scummvm \
  | python3 -c 'import json,sys; print(json.dumps([line[3:] for line in sys.stdin.read().splitlines()]))')"
sbx exec -e PROJECT_SOURCE_REV="$REV" \
  -e PROJECT_VENDOR_DIRTY_PATHS_JSON="$PROJECT_VENDOR_DIRTY_PATHS_JSON" \
  -w "$PWD" "$SBX" bash -lc \
  'source "$IDF_PATH/export.sh" >/dev/null 2>&1 && bash tools/build.sh'
sbx exec -w "$PWD" "$SBX" bash -lc \
  'source "$IDF_PATH/export.sh" >/dev/null 2>&1 && python -m unittest discover -s tests -v'
```

`tools/build.sh` deletes and rebuilds the project `build/` directory and the two selected board outputs in `dist/`, selects the board's chip target, and compiles the firmware. It calls `tools/merge_image.py --build-dir build --output ...` to read IDF's `flash_args` and create the compact merged image; inputs outside the build directory are rejected. It calls `tools/write_manifest.py` to record revision, source-tree hashes, the ScummVM pin and dirty paths, toolchain, offsets, image size and SHA-256. These helpers run in SBX, not on the host. Do not place game data in tracked source or build inputs; `local/games/` is the ignored metadata-inspection exception above, never a build input. The raw image includes `0xFF` between segments; the manifest records the board's flash offsets: Sunton bootloader at `0x0`, partition table at `0x8000`, app at `0x10000`; the Waveshare P4 bootloader at `0x2000` (ESP32-P4 ROM requirement), partition table at `0x8000`, app at `0x10000` and LittleFS at `0xc10000`.

### Explicit board selection (#56)

Omitting `BOARD` (or passing `BOARD=sunton`) selects the maintained Sunton
ESP32-8048S050: `esp32s3`, `sdkconfig.defaults`, `partitions.csv`,
`dependencies.lock` and the unchanged `dist/esp-of-the-beholder-sunton.bin`/`.json`
output names. `BOARD=waveshare-esp32-p4-wifi6-touch-lcd-5` selects the
Waveshare ESP32-P4-WIFI6-Touch-LCD-5 (see the next section); it is the primary
hardware platform but is never selected implicitly. Select a board explicitly
with the same host revision and dirty-path variables as above:

```sh
sbx exec -e PROJECT_SOURCE_REV="$REV" \
  -e PROJECT_VENDOR_DIRTY_PATHS_JSON="$PROJECT_VENDOR_DIRTY_PATHS_JSON" \
  -e BOARD=sunton -w "$PWD" "$SBX" bash -lc \
  'source "$IDF_PATH/export.sh" >/dev/null 2>&1 && bash tools/build.sh'
```

| `BOARD` | Target | Defaults | Partitions | Component lock | Artifacts |
| --- | --- | --- | --- | --- | --- |
| `sunton` (default) | `esp32s3` | `sdkconfig.defaults` | `partitions.csv` | `dependencies.lock` | `dist/esp-of-the-beholder-sunton.*` |
| `waveshare-esp32-p4-wifi6-touch-lcd-5` | `esp32p4` | `sdkconfig.defaults.waveshare-esp32-p4-wifi6-touch-lcd-5` | `partitions.waveshare-esp32-p4-wifi6-touch-lcd-5.csv` | `dependencies.waveshare-esp32-p4-wifi6-touch-lcd-5.lock` | `dist/esp-of-the-beholder-waveshare-esp32-p4-wifi6-touch-lcd-5.*` |

`BOARD` selects the target, base defaults, component lock and artifact stem
before the independent `BUILD_PROFILE` overlay is applied. Unknown
identifiers (including generic names such as `waveshare-p4`) fail with an
explicit error before deleting `build/` or existing artifacts. A host
environment variable is not automatically forwarded to SBX; use
`sbx exec -e BOARD=...`. For direct IDF configuration, use
`idf.py -B build -D BOARD=<board> set-target <target>` with the usual
`PROJECT_SOURCE_REV`; CMake defaults to Sunton and rejects an unsupported
board or a mismatched target. The clean build helper, not incremental IDF,
remains the verified config/profile-reset path. Both boards share `build/`,
so build them sequentially; `dist/` keeps each board's outputs. If
configuration fails, check the board spelling and target; do not bypass the
guard or flash a stale output. Board-specific managed components are declared
with `rules: - if: "target == esp32p4"` in `main/idf_component.yml`; editing
that manifest changes `manifest_hash` in both locks without changing the
Sunton dependency set.

`main/board.h` is the board-independent initialization and screenshot
contract; `main/board_display.h` remains the presentation and geometry
contract. CMake selects each board's display, touch and SD sources as one
group and supplies the board's startup name. Screenshot accounting and touch
injection bounds use the dimensions returned by `board_display_size()` rather
than a panel constant in the serial endpoint. Game rules remain in game
coordinates; panel geometry stays in the board implementation.

The manifest records the board, target, compiler (`xtensa-esp-elf-gcc` or
`riscv32-esp-elf-gcc` from the pinned image) and the board's flash offsets
from `config/toolchain.lock.json`'s `boards` map. The vendored ScummVM
external build derives its `--host` alias and compiler flags from the
IDF-selected compiler instead of hardcoding `xtensa-esp32s3-elf`. The serial
protocol and screenshot decoder accept panels up to 1280 pixels in each
dimension. `tools/decode_backtrace.py` accepts both Xtensa and RISC-V
backtraces.

Focused host checks (run in the pinned SBX) cover default/explicit selection,
artifact names, unknown-board output preservation and CMake board/target
guards:

```sh
sbx exec -w "$PWD" "$SBX" bash -lc \
  'source "$IDF_PATH/export.sh" >/dev/null 2>&1 && python -m unittest discover -s tests -p "test_build_tools.py" -v'
```

Before comparing builds, preserve the baseline resolved `build/sdkconfig`,
ELF, app and manifest under an ignored `captures/` subdirectory. Compare
resolved configs, driver selection, compiler flags and loadable code, not
just image length. Source revision strings, build timestamps and ELF/debug
symbol names can change the binary hash without changing application
behavior. Off-device equivalence does not establish hardware acceptance.

Off-device evidence (2026-11-28, implementation revision `9b532eb47e2`,
baseline main `9af2158b13e`, pinned SBX/IDF v6.1.1): clean default and
explicit `BOARD=sunton` debug builds succeeded, and all 117 host tests
passed (nine focused build-tool tests). Both resolved configs match the
baseline byte-for-byte. All 1,008 compiler input files and flags match after
excluding the source-revision and board-name definitions. Default and
explicit builds have byte-identical flash/IRAM executable sections.
Startup and the five linked board initialization/screenshot functions have
matching decoded instructions after normalizing linked addresses and renamed
symbols; the serial capture bookkeeping now stores board-reported snapshot
size instead of logging a hardcoded size. The startup sequence and driver
source bodies are otherwise unchanged. App size is unchanged at 3,854,288
bytes; the default merged image is 15,794,176 bytes with SHA-256
`fdc0bff388b0a0c1dea8ca409953ab154cbff4b6b78536b75427f2b4d156381b`.
The baseline hash is
`20e8c4ed8f62810ec9fa47b50b23208196f116bbe218bd4b7612fd059ede6c41`;
the whole firmware is **not byte-identical** across revisions. Code has the
small capture-accounting change as well as changed provenance and linked
addresses. The vendored ScummVM hash remains identical and clean. No device
was accessed; runtime/hardware equivalence is not newly verified.

### Waveshare ESP32-P4-WIFI6-Touch-LCD-5 (#18)

Board identifier and artifact stem: `waveshare-esp32-p4-wifi6-touch-lcd-5`
(source files `main/board_waveshare_esp32_p4_wifi6_touch_lcd_5*.{c,h}`);
display name "Waveshare ESP32-P4-WIFI6-Touch-LCD-5". This is the exact 5-inch
product at <https://docs.waveshare.com/ESP32-P4-WIFI6-Touch-LCD-5>, not a
generic P4 devkit or the 7-inch board. Pinned vendor references: board
examples `waveshareteam/ESP32-P4-WIFI6-Touch-LCD-5` commit
`8f7f3fc60c31701c4382f3adf60da64c1ed06dd1` (BSP
`waveshare/esp32_p4_wifi6_touch_lcd_5` 1.0.4 and its schematic) and managed
component `espressif/esp_lcd_hx8394` 2.1.0. Vendor IDF guidance (>=5.3.1) is
satisfied by the pinned v6.1.1 and its bundled `riscv32-esp-elf-gcc`.

Build with the usual variables and `-e BOARD=waveshare-esp32-p4-wifi6-touch-lcd-5`:

```sh
sbx exec -e PROJECT_SOURCE_REV="$REV" \
  -e PROJECT_VENDOR_DIRTY_PATHS_JSON="$PROJECT_VENDOR_DIRTY_PATHS_JSON" \
  -e BOARD=waveshare-esp32-p4-wifi6-touch-lcd-5 -w "$PWD" "$SBX" bash -lc \
  'source "$IDF_PATH/export.sh" >/dev/null 2>&1 && bash tools/build.sh'
```

Hardware mapping implemented (from the pinned BSP/schematic, verified only as
far as the device evidence below):

| Function | Implementation |
| --- | --- |
| Chip / memory | ESP32-P4 rev >= v3.0 (`CONFIG_ESP32P4_REV_MIN_300`; device reports v3.2), 32 MB QIO flash, 32 MB hex PSRAM at 200 MHz |
| Display | HX8394 720x1280 MIPI-DSI, 2 lanes at 700 Mbps, RGB565 DPI with two PSRAM frame buffers; MIPI PHY powered from on-chip LDO channel 3 at 2500 mV; reset GPIO27; backlight GPIO26 (on/off only) |
| Touch | GT911 on I2C SDA GPIO7 / SCL GPIO8 at 400 kHz, address 0x5D or 0x14, polled; raw coordinates are portrait 720x1280 |
| microSD | SDMMC slot 0, 4-bit, CLK43 CMD44 D0-D3 GPIO39-42, internal pull-ups, card power from on-chip LDO channel 4, high speed; mounted read-only by the shared FAT policy |
| Console | USB-to-UART port (`/dev/cu.usbmodem*` on macOS), ROM at 115200, app at 230400 |
| Flash layout | bootloader `0x2000`, partition table `0x8000`, NVS `0x9000` (24K), factory app `0x10000` (12 MB), LittleFS `scummdata` `0xc10000` (8 MB) |

Presentation: the board reports a 1280x720 logical landscape surface. The
shared `display_present` code composes into one of two 64-byte-aligned
landscape PSRAM shadows (one per DPI frame buffer, so per-buffer damage stays
valid) and returns the rectangles it wrote. `panel_rotate_rect()` rotates only
those rectangles 90 degrees into the portrait DPI buffer, then `draw_bitmap`
writes back cache for the dirtied rows and selects that buffer; presentation
waits for `on_frame_buf_complete` before reusing a buffer. Logical (x,y) maps
to panel (719-y, x); touch applies the inverse `panel_unrotate_point()`.
Screenshots copy the displayed landscape shadow, so captures are 1280x720.
Every 10 s the display logs `rotate_avg/max_us`, rotated pixels and
completion/timeouts for measurement. PPA rotation, L2/XIP tuning, higher
PSRAM clocks and Sunton bounce-buffer/restart tuning are **not** adopted;
evaluate them only with measured correctness and benefit. The bootloader is
0x5e10 bytes with only 0x1f0 free before `0x8000`; enabling bootloader
features needs a partition-table offset review.

Host flow (identify first: `python -m esptool --port "$PORT" chip-id` must
report ESP32-P4; never write the Sunton CH340 or the onboard ESP32-C6):

```sh
# Full layout write; overwrites NVS and LittleFS saves. Greg authorized
# erase/repartition/flash of this development board with no backup.
python -m tools.host_device flash --port "$PORT" \
  --board waveshare-esp32-p4-wifi6-touch-lcd-5 --confirm-layout-write
# Faster app-only iteration when the partition table is unchanged (keeps saves):
python -m esptool --chip esp32p4 --port "$PORT" -b 921600 \
  write-flash 0x10000 build/esp_of_the_beholder.bin
python -m tools.host_device monitor --port "$PORT" --seconds 30 --reset \
  --output captures/p4-boot.raw \
  --manifest dist/esp-of-the-beholder-waveshare-esp32-p4-wifi6-touch-lcd-5.json
python -m tools.host_device screenshot --port "$PORT" \
  --board waveshare-esp32-p4-wifi6-touch-lcd-5 --output captures/p4.frames
```

The full merged flash took about 330 s at the default 115200 flash baud;
pass `--baud 921600` (or set `ESPTOOL_BAUD`) to shorten it, falling back to
115200 if verification fails. For app-only flashing, apply the save-preserving
partition comparison above using the P4 layout (factory `0x10000`/`0xc00000`,
scummdata `0xc10000`/`0x800000`) and P4 artifacts. Decode screenshots in SBX
with `python -m tools.decode_screenshot captures/p4.frames captures/p4.png`.
Runtime `tap`/`drag`/`press` use logical landscape coordinates (0-1279,
0-719); the firmware rejects points outside the board size.

Device evidence (2026-11-28, board MAC e8:f6:0a:e9:7e:ce, chip v3.2, source
`28403ffb006` plus uncommitted port changes): after `esptool erase-flash`
and a verified full flash, boot reached `HX8394 720x1280 DSI ready; logical
1280x720 rotation=90` and `GT911 found at 0x5d; configured 720x1280`
(`captures/p4-boot1.raw`, `captures/p4-boot2.raw`). The startup colour-bar
screenshot decoded with valid CRCs as 1280x720 landscape bars
(`captures/p4-bars.png`). The SD mount failed with
`sdmmc_init_ocr: send_op_cond (1) returned 0x107` (ESP_ERR_TIMEOUT), so
ScummVM did not start because no card was in the P4 slot yet.

With the game card inserted (same board, app-only image from source
`289bcb1077e`, app compile time `Nov 28 2026 22:00:33`, merged-image SHA-256
`f67b7e6d2d900449310dea081fe40166140e10be0c2ddbead64f5f4c6b9880c1`), a reset
boot (`captures/p4-sd-boot1.raw`) logged `read-only SD mounted at /sdcard`,
detected `kyra:eob` (DOS/English), mounted LittleFS (2043904/8388608 bytes
used), passed `kyra.dat checksum` and ran EOB1 with no allocation failures.
CRC-validated screenshots show the title (`captures/p4-eob-intro.png`,
mid-dissolve), character generation (`captures/p4-eob-intro2.png`) and the
native keyboard with `TEST 1` typed by Greg on the physical panel
(`captures/p4-eob-intro3.png`). A passive 25 s log during that play
(`captures/p4-play-stats.raw`, debug profile) reported `full=0`, no
frame-sync timeouts, compose avg 12–18 ms, rotate avg 8–12 ms, present avg
22–28 ms, with present max up to ~114 ms for large damage (intro palette fades
redraw the full 1280x720 frame at ~100–120 ms).

Continuing on the same running image (no reflash or reset): Greg finished a
four-character party on the physical panel and entered the dungeon
(`eobpak` opened, `allocation_failures=0`; `captures/p4-play-log1.raw`,
`captures/p4-play-b.png`), using the on-screen arrow pad and picking up an
item. Serial-injected forward, turn and blocked-move taps then produced
distinct CRC-validated dungeon views (`captures/p4-play-fwd1.png`,
`captures/p4-play-turn1.png`, `captures/p4-play-w3.png`,
`captures/p4-play-e5.png`); no frame-sync timeouts or errors were logged.
**Physical check passed (Greg, 2026-11-28):** the landscape picture is upright
and stable and taps land on the intended controls. That acceptance covers
orientation and touch mapping only; the slow full-frame fades above are a
separate, still-open debug-profile performance item.

Save/load on the P4 LittleFS (`scummdata`) was verified through serial input:
CAMP → Game Options → Save Game listed an existing `FIRST SAVE` slot, which
was left untouched; the first empty slot was named `P4 TEST` with
`tools.host_device text` and saved (`captures/p4-save-slots.png`,
`captures/p4-save-name1.png`). After moving the party to a different square
and facing (`captures/p4-save-moved.png`), loading `P4 TEST`
(`captures/p4-load-list.png`) restored the saved view: rows 0-630 of
`captures/p4-load-done.png` match `captures/p4-save-state.png` byte for byte
(only the message bar differs). No errors or allocation failures were logged
(`captures/p4-load-after.raw`). The SD card was only read. That check did not
test save persistence across a power cycle.

**Human-accepted gameplay (Greg, 2026-11-28):** a short physical play test on
the P4 ran well. Greg: "so far colors and quickness are much better than the
sunton board". This is subjective acceptance of the debug-profile build, kept
separate from the serial save/load check above; it is not an FPS measurement.
Greg subsequently confirmed that all bring-up testing was complete. He did not
provide additional individual observations or timings with that confirmation.

**Flash-write panel flashes (fixed in `e99e566`, physical save check
passed):** during that play test the whole panel flashed whenever
LittleFS wrote flash (saves). Cause, verified in IDF 6.1.1
`components/esp_lcd/dsi/esp_lcd_panel_dpi.c`: the DPI driver re-arms the
frame DMA from the DW-GDMA end-of-frame ISR (`mipi_dsi_dma_trans_done_cb`).
Without `CONFIG_LCD_DSI_ISR_CACHE_SAFE` that ISR is not IRAM-resident, so
it is deferred while a flash erase/write disables the cache and the DSI link
receives no pixels. The P4 defaults now set `CONFIG_LCD_DSI_ISR_CACHE_SAFE`
and `CONFIG_DW_GDMA_ISR_IRAM_SAFE`; the driver then rejects frame callbacks
outside IRAM, so `on_frame_buf_complete` must stay `IRAM_ATTR` and touch only
internal RAM. Flash auto-suspend (`CONFIG_SPI_FLASH_AUTO_SUSPEND`, which
excludes this option) was not used. A P4 rebuild of `7115ef3` (no firmware
input changed since `e99e566`) resolved `CONFIG_IDF_TARGET="esp32p4"`,
`CONFIG_LCD_DSI_ISR_CACHE_SAFE=y`, `CONFIG_LCD_DSI_ISR_HANDLER_IN_IRAM=y`,
`CONFIG_LCD_DSI_ISR_IRAM_SAFE=y`, `CONFIG_DW_GDMA_ISR_IRAM_SAFE=y`,
`CONFIG_DW_GDMA_OBJ_DRAM_SAFE=y`, with `CONFIG_SPI_FLASH_AUTO_SUSPEND`
unset (`captures/p4-flicker/p4-resolved-sdkconfig`). Sunton is unaffected (its resolved
config has neither option). Device evidence (`captures/p4-flicker/`): the
installed partition table matched the build, the app was written app-only at
`0x10000` (app SHA-256 `0951afca…2b48`, manifest `e99e566`), the boot showed
no callback-registration error, and overwriting slot 001 `P4 TEST` (never
`FIRST SAVE`) completed without errors. Frame-done callbacks ran at 54.98 Hz
from boot through the save (1186 at 23.96 s, 10912 at 200.86 s) versus
54.97 Hz in the boot window, with `timeouts=0`: the frame ISR kept pace through
the save (supporting evidence only; no pre-fix counter baseline was taken).
**Physical save check passed (Greg, 2026-11-28):** on the installed `e99e566`
app, the picture stayed steady and Greg observed no flash while saving. This
is a bounded physical observation, not a sustained stability test; screenshots
cannot show panel flashes.
**Reset reload (serial-driven):** after an RTS hard reset of the same `e99e566`
app, the boot mounted SD and LittleFS with `kyra.dat checksum PASS`. Using
`Load Game in Progress`, the post-flicker slot 001 save (`P4 TESTW`; the
flicker-check overwrite renamed it) loaded into the dungeon with the full party
(`captures/p4-reboot/`, `captures/reboot-1..4.png`), and `FIRST SAVE` was
untouched. This was a reset, not a USB power removal.

**Evidence limits and follow-ups:** the recorded serial-driven check did not
reach combat or verify save persistence across full power removal; the
duration of Greg's play test was not recorded. Full-frame fades took roughly
110 ms in the debug profile; performance-profile timing and any PPA speed-up
remain unverified. Sustained physical stability has not been documented.
Greg's overall testing confirmation does not supply details for those
individual checks. Camera, Wi-Fi/C6, microphone and PPA acceleration are out
of scope for this initial port; audio is covered in
[Waveshare P4 audio](#waveshare-p4-audio-63).

Troubleshooting:

- `send_op_cond ... 0x107` at boot: no card is responding in the P4 TF slot
  (the slot has no card-detect line). Insert the read-only game card and
  reset; do not format or write it.
- A regular one-game-pixel black grid over the title screen is EOB1's own
  intro dissolve captured mid-transition, not a composition fault; a later
  screenshot shows the finished frame.
- `updateScreen took ~100-120 ms` during intro fades: each palette change
  recomposes and rotates the whole 1280x720 surface in software on the debug
  profile. Incremental gameplay updates are much cheaper (see the `present`
  stats line every 10 s).
- `DPI clock adjusted from 58.00 MHz to 60.00 MHz`: expected; the DSI driver
  rounds the vendor 30 Hz timing to its PLL step.
- `The 3Ah command has been used and will be overwritten`: expected vendor
  HX8394 init warning.
- `input queue full; retrying touch event` while ScummVM is not running is
  shared, pre-existing behaviour: nothing consumes touch input.
- Whole-panel flashes during saves or other LittleFS writes: confirm the
  resolved `build/sdkconfig` has `CONFIG_LCD_DSI_ISR_CACHE_SAFE=y` and
  `CONFIG_DW_GDMA_ISR_IRAM_SAFE=y`. An `esp_lcd_dpi_panel_register_event_callbacks`
  error at boot means a registered callback or its context is not in
  IRAM/internal RAM. The DSI underrun flag does not diagnose this.
- A blank panel with a successful boot log: check the backlight (GPIO26) and
  the DSI PHY LDO line; on panel/rotation doubts, compare a screenshot (logical
  shadow) with what a human sees on the panel.

### Waveshare restart blanking (#87)

**Exit to DOS** reaches `engineDone()` and calls `esp_restart()` while the panel is lit. Both DOS title menus flash the selected text (`GUI_EoB::simpleMenu_flashSelection`) and return `-5`. `EoBCoreEngine::go()` posts quit without a final palette change or full-screen clear, and `engineDone()` runs before engine destruction. The backend's `quit()` and return from `scummvm_main()` use the same restart. This is separate from the in-game dialogue watchdog issue (#81). Camp Quit still returns to the title without restarting on this board.

**First candidate (`2e24397608b`, 2026-12-20):** The Waveshare display handler drives GPIO26 low and requests a single-pad hold before software restart. Display initialization preloads low, enables output and releases any hold before allocating buffers. The first DMA completion after submitting the splash starts transferring the selected buffer; the next confirms its transfer. The backlight waits for both within the existing 100 ms timeout. Once lit, normal swaps still wait for one completion. After a verified app-only install Greg saw a shorter but still visible teal flash on Exit to DOS; hardware Reset was clean. The exact timing and cause remain unknown.

**Software restart follow-up:** The first candidate left the HX8394 active as ESP-IDF stopped DMA. The shutdown handler now also queues the panel's Display Off command while video is still running. ESP-IDF v6.1.1 invokes this handler before suspending the scheduler and disabling interrupts. Two fresh DMA completions after the command allow the current frame and one full subsequent frame to run. The 100 ms timeout bounds only the frame wait. IDF waits for command FIFO space without a timeout; this is the only panel command after initialization. The callbacks do not confirm the panel acted on the command. Hardware Reset bypasses the handler; panel startup, the splash, selector and save policy are unchanged.

**Off-device check:** 56 tests passed in pinned SBX with `python -m unittest tests.test_waveshare_backlight tests.test_boot_ui tests.test_eob_simple_menu tests.test_eob_autosave_preference tests.test_resume_state tests.test_panel_rotate tests.test_scanout_fill`. The backlight fixture runs the board helpers with simulated GPIO, panel commands and DMA events, including shutdown before initialization, a stalled stream and counter wrap. It cannot verify electrical hold through reset or what the panel displays.

**Physical result (`0074df76b58`, 2026-12-21):** Greg watched the Waveshare reboot from **Exit to DOS** and saw no teal flash. The verified app-only install was 4,553,248 bytes (SHA-256 `14bbfa46511750c5a888e2bdfb88135b1427ffa96cc0b2ae1b92a72996211a93`). A clean hardware Reset was visually confirmed on `2e24397608b` only, not separately on `0074df76b58`.

**Regression procedure:** With exclusive access, confirm the ESP32-P4 and use the [app-only procedure](#app-only-flash-when-preserving-saves) with the [Waveshare layout and artifacts](#waveshare-esp32-p4-wifi6-touch-lcd-5-18) after matching the partition table. Tap a game with a known last save, confirm it loads, then use Camp Quit to reach its title. Watch **Exit to DOS** through black, the Torchgate splash and the selector. Separately press hardware Reset at the lit selector. Record any flash and whether the backlight returns for each path. Reset and power transitions can bypass the hook; the app cannot blank the panel before it gains control.

If the flash remains, check for shutdown registration, GPIO hold, `panel off before restart failed` or `frame-sync timeout during display shutdown` warnings. A slow-motion recording can distinguish a flash as the title disappears from one as the splash appears. If necessary, compare GPIO26 with the panel reset line (GPIO27) across restart. Neither the boot log nor a framebuffer capture proves a clean transition.

### Waveshare P4 audio (#63)

Game audio plays through the onboard ES8311 codec and NS4150B mono amplifier
to the 2-pin GH1.25 `SPK` header (8 Ω, 2 W). Only the P4 enables it
(`CONFIG_BEHOLDER_AUDIO=y` in its defaults). The option defaults to off, and
`main/CMakeLists.txt` rejects it for Sunton, which keeps `NullMixerManager`
(Sunton audio is parked, see [Sunton audio findings](#sunton-audio-findings-8)).

Signal path: ScummVM `Audio::MixerImpl` (`main/esp-mixer.cpp`,
`EspMixerManager`) runs on an `audio` task and mixes one block of signed 16-bit
stereo at a time. The pure-C helpers in `main/audio_pcm.c` (host-tested in
`tests/test_audio_pcm.py`) downmix it to L=R mono for the single speaker,
apply gain, collect stats and pace late blocks. The result goes to the board
sink returned by `board_audio_open()` (`main/board.h`, `main/audio_output.h`).
The P4 sink (`main/board_waveshare_esp32_p4_wifi6_touch_lcd_5_audio.c`) is
the only board-specific part:

| Item | Value (vendor BSP 1.0.4 / schematic) |
| --- | --- |
| I2S | MCLK GPIO13, BCLK GPIO12, WS GPIO10, DOUT GPIO9; standard Philips, 16-bit stereo, APLL clock, MCLK 256×fs |
| Codec control | ES8311 at 7-bit 0x18 (0x19 probed as fallback) on the I2C bus shared with GT911 touch (SDA GPIO7, SCL GPIO8), created once by `waveshare_p4_i2c_bus()` |
| Amplifier | NS4150B enable on GPIO53 (active high, pulled down), switched by `esp_codec_dev` |
| Codec driver | `espressif/esp_codec_dev` 1.6.2 (P4 only), ES8311 support only; other codecs disabled in the P4 defaults |
| Cache safety | `CONFIG_I2S_ISR_IRAM_SAFE=y`: the I2S/GDMA ISR stays in IRAM during flash writes; the `on_send_q_ovf` underrun counter is `IRAM_ATTR` with an internal-RAM context |

Settings live in `main/Kconfig.projbuild` (menu "ESP of the Beholder audio").
Change them in the board's `sdkconfig.defaults`, never in `build/sdkconfig`:

| Option | Default | Notes |
| --- | --- | --- |
| `BEHOLDER_AUDIO_SAMPLE_RATE` | 44100 | Mixer and I2S rate; 22050 if the mixer CPU cost becomes a problem |
| `BEHOLDER_AUDIO_BLOCK_FRAMES` | 512 | 11.6 ms per block at 44.1 kHz |
| `BEHOLDER_AUDIO_DMA_BLOCKS` | 6 | I2S DMA descriptors of one block each (about 70 ms queued) |
| `BEHOLDER_AUDIO_VOLUME_PERCENT` | 100 | Digital gain before the codec |
| `BEHOLDER_AUDIO_TEST_TONE_MS` | 0 | A non-zero value plays a quiet triangle tone for this long at start, for wiring checks |
| `BEHOLDER_AUDIO_TASK_CORE` / `_PRIORITY` | 0 / 6 | ScummVM runs on core 1 at priority 4; touch uses priority 5 |

Speaker volume (#64) is a player setting, not a Kconfig option. Tap **Camp > Preferences > Volume** to step through the levels, wrapping from 10 back to 1. The row shows “Volume: N of 10” directly under **Sounds**. **Sounds** and **Bar Graphs** behave as before.

- **Settings.** The backend registers `device_volume_levels`=10 and
  `device_volume`=3. The engine shows the row only when those defaults exist,
  so it doesn't appear on Sunton, on other platforms or in stock ScummVM. It
  is also limited to DOS and to non-Chinese menus.
- **Applying a tap.** The engine writes `device_volume` to the application
  domain of `/scummvm-data/scummvm.ini` and calls
  `OSystem::applyBackendSettings()`. The backend maps the level with
  `audio_volume_db()` in `main/audio_pcm.c` and passes it to the sink's
  `set_volume_db`, which on the P4 is the ES8311 DAC gain over I2C.
- **Levels.** 1–10 are −24, −18, −12, −9, −6, −3, 0, +3, +6 and +9 dB.
  Level 3 keeps the −12 dB that passed the listening test. Levels 8 and 9
  were added after Greg found level 7 quieter than expected, and level 10
  after he heard 7, 8 and 9 each get louder. Saved levels 1–9 keep their
  meaning. Out-of-range values clamp to 1 or 10.
- **Codec mapping.** esp_codec_dev 1.6.2 subtracts the board's declared
  amplifier/codec gain offset (20·log10(3.3 V / 5 V) ≈ −3.6 dB), then writes
  ES8311 DAC volume register 0x32 (0x00 = −95.5 dB, 0xBF = 0 dB, 0xFF =
  +32 dB, 0.5 dB steps). The sink reads the register back and logs
  `waveshare-p4-audio: volume X dB: DAC register 0xNN, ±G dB digital`.
  Read-back values on the device:

  | Level | Request | Register | DAC digital gain | Mixer peak limit before DAC clipping |
  |---|---|---|---|---|
  | 1 | −24 dB | 0x96 | −20.5 dB | — |
  | 2 | −18 dB | 0xA2 | −14.5 dB | — |
  | 3 | −12 dB | 0xAE | −8.5 dB | — |
  | 4 | −9 dB | 0xB4 | −5.5 dB | — |
  | 5 | −6 dB | 0xBA | −2.5 dB | — |
  | 6 | −3 dB | 0xC0 | +0.5 dB | 30,934 |
  | 7 | 0 dB | 0xC6 | +3.5 dB | 21,899 |
  | 8 | +3 dB | 0xCC | +6.5 dB | 15,503 |
  | 9 | +6 dB | 0xD2 | +9.5 dB | 10,975 |
  | 10 | +9 dB | 0xD8 | +12.5 dB | 7,770 |

  All ten levels were read back on the device and match the driver formula.
  No register or
  clamp caps levels 8 to 10, since 0xD8 is well below 0xFF. Level 6 and
  above add digital gain in the DAC, so a loud enough mixer peak can clip
  there.
- **Persistence.** Leaving the camp menu flushes the level with the other
  settings (`writeSettings()`), and boot applies it before the game starts.
- **Logging.** Each change logs
  `scummvm: device volume level N/10 (X dB)`.

Device evidence for the first, seven-level build (2026-11-28, source
`05ae6f910b5`): the partition table
matched, so only the app was flashed, with the hash verified; the saves
were kept.

- Boot logged `device volume level 3/7 (-12 dB)`.
- In P4 TESTW, Camp → Preferences showed "Sounds are ON", "Volume: 3 of 7"
  and "Bar Graphs are ON" in the native style.
- Nine serial taps on the Volume row logged levels 4, 5, 6, 7, 1, 2, 3, 4
  and 5.
- After leaving the camp and resetting, boot logged level 5/7 (−6 dB).
  Level 3 was then restored, and it too persisted across a reset.
- There were no underruns.

Greg reported that the volume control worked well, but the highest setting
sounded quieter than expected. No new default was selected, so it remains
level 3.

Levels 8 and 9 (2026-11-28, source `c6e3608e817`, app SHA-256
`a56f12802cdf61b12367e23c2c0c24834df3d30edaa8e839f396d0bb490e6084`,
4,335,472 bytes): the partition table matched, so the app was written app-only
with the hash verified and the saves were kept. Greg's saved level 4 loaded
as `4/9`, and Preferences showed "Volume: 4 of 9". Taps logged levels 5 to 9
with the register values in the table above. After leaving the camp and
resetting, boot applied 9/9. At level 9 (`headroom=10975`):

- Intro music peaked at 4,957 per 10 s window, which is about 14,800
  (−6.9 dBFS) after DAC gain.
- In-dungeon weapon and step effects peaked at about 2,300.
- `over=0`, `underruns=0` and `late=0` throughout, with `cpu` at 13–26%.

Real monster combat was not reached over serial. Peaks were captured only at
level 9. No loud passage (combat, or sound effects over music) was captured at
any level, and levels 7 and 8 have no serial peak capture. Their headroom is
computed from the register table, not measured: about 21,900 at 7 (+3.5 dB)
and 15,500 at 8 (+6.5 dB). The mixer applies no level-dependent gain, so the
same mixer peak would clear 7 and 8 by more than it clears 9.

Greg's listening check (2026-11-28): each step from level 7 to 8 to 9 is
audibly louder. In a later play session Greg reported that level 9 "in
combat is fine": no audible distortion during loud combat.

Level 10 (+9 dB, 0xD8) was added afterwards and has not been heard. Device
evidence (2026-11-28, source `8cf3de7d31c`, app SHA-256
`a97cf653bc51984cd4ac7e44f2b89a884f1bdd82f677f0795682f0d5d54eacb0`,
4,335,472 bytes): the partition table matched, so the app was written
app-only with the hash verified and the saves were kept.

- Greg's saved level 8 loaded as `8/10`, and Preferences showed "Volume: 8
  of 10". Taps stepped through 9 and 10 ("Volume: 10 of 10"), then wrapped
  through 1 to 10, reading back every register in the table above.
- After leaving the camp and resetting, boot applied 10/10. Level 8 was then
  restored the same way and persisted across a reset.
- A 90 s intro capture at level 10 (`headroom=7770`) peaked at 4,986, with
  `over=0`, `underruns=0`, `late=0` and `cpu` at 16–25%. That is about 3.9 dB
  of margin on a quiet passage, not evidence that loud combat will stay clean.
- One earlier boot capture at level 10 ended in a brownout reset
  (`E BOD: Brownout detector was triggered`) about 44 s in. It came during
  silence (`peak=0`), right after unscripted physical touches on the panel.
  The cause is unknown, and it did not recur in the 90 s rerun or the other
  captures. No other capture in this work has shown a brownout.

**Unverified:** how level 10 sounds, including distortion during loud
combat, and whether loud combat over music exceeds the measured peaks or
reaches `over` at 10. Serial stats cannot judge analogue distortion. Also
unverified: the cause of the single brownout.

Every 10 s the log prints
`audio: stats sink=es8311 blocks=... silent=... peak=... clipped=... short=... underruns=... late=... dropped=... mix_avg_us=... mix_max_us=... budget_us=... cpu=...% stack_free=... codec_gain_half_db=... headroom=... over=...`.
`underruns` counts I2S DMA send-queue overflows, meaning the codec replayed
silence. `late` and `dropped` count blocks the pacer discarded to recover.
`cpu` is the mixer's share of the block budget. `clipped` counts samples
the mixer saturated before any gain. `codec_gain_half_db` is the DAC digital
gain read back from the codec, in 0.5 dB steps. `headroom` is the largest
mixer sample that gain leaves under full scale (32768 means no positive
gain), and `over` counts samples above it. A non-zero `over` means the
DAC clipped. Boot shows
`waveshare-p4-audio: ES8311 at 0x18, 44100 Hz ...` and `audio: mixer ...`.
If the codec setup fails, the backend logs a warning and continues silent on
`NullMixerManager`.

Device loop: build P4 in SBX and flash app-only as described above (the
partition table is unchanged), then capture
`python -m tools.host_device monitor --port "$PORT" --seconds 45 --reset ...`.
Host USB commands for the P4 need esptool 5 (`~/.venvs/esp-beholder-host`);
host esptool 4.7.0 failed to connect to it with `Serial data stream stopped`.
A human must judge the sound itself, because the serial stats cannot show
crackle, volume or speaker wiring.

Device evidence (2026-11-28, MAC e8:f6:0a:e9:7e:ce, source `de76b22221b`,
debug profile, app SHA-256 `be187a156623e2dc37798c0dec5cf881c3975aa74117f4bb1722408609bad3d1`,
4,333,216 bytes): the installed partition table matched the build, and the app
was written app-only at 921600 with the hash verified, so the saves were kept.
Boot found the ES8311 at 0x18 and enabled the amplifier. During the EOB1 intro
music (`captures/p4-audio-1/boot.raw`) the stats showed peak about 5000,
`underruns=0 late=0 dropped=0 short=0 clipped=0`, `mix_avg_us` 1.8–2.5 ms,
`mix_max_us` at most 4.9 ms against the 11.6 ms budget (15–21% of a block),
and 7 KB of task stack free. One later boot logged a single 11.3 ms
`mix_max_us` at music start, still with no late block. Display A/B on the same
source with `CONFIG_BEHOLDER_AUDIO` off (`boot-noaudio.raw`): intro frames per
10 s window were unchanged (34), and `compose_avg_us` was about 95 ms off
versus 100 ms on (shared PSRAM bandwidth), with `timeouts=0` in both.

Greg's listening and play test on that `de76b22221b` install (2026-11-28)
passed. A speaker is fitted on `SPK`. The intro music was clean, with no
crackle or dropouts. In-game sound effects played. Saving over a slot
produced no click or gap, and the picture stayed steady. At −12 dB the output
was "about as minimal as listenable", which led to the in-game volume control
below (#64).

**Not yet verified:** the performance profile and long sessions.

Troubleshooting:

- No `waveshare-p4-audio` line and `ES8311 not found`: check the I2C bus (touch
  shares it). A touch failure at boot also points to the bus.
- Stats look normal but there is no sound: check the speaker on the `SPK`
  header and the amplifier line. Set `BEHOLDER_AUDIO_TEST_TONE_MS` to rule
  out game state, and raise the Camp → Preferences volume towards 10 of 10.
- Distortion at high levels: check `over` in the stats. If it is non-zero, the
  DAC clipped digitally, so lower the level. If `over=0` and it still
  distorts, the amplifier or speaker is the limit.
- Volume row missing from Preferences: look for the boot line
  `device volume level ...`. Without it, the sink failed to open or has no
  volume control.
- `underruns`/`late` rising: the mixer is missing its budget. Check
  `mix_max_us` and `cpu`, then consider 22050 Hz or more DMA blocks (this adds
  latency).
- Clicks only while saving: confirm the resolved config has
  `CONFIG_I2S_ISR_IRAM_SAFE=y`. The mixer task itself still runs from flash
  and stalls during writes, so a longer DMA queue is the next lever.

### Periodic Game auto save (#68)

With a battery fitted, the Waveshare restarts whenever USB is plugged in or
unplugged (#67). The POWER button cuts power, so the firmware gets no
clean-shutdown signal. Every boot is therefore treated as a possible power
loss, and the goal is to make a restart cheap.

`CONFIG_BEHOLDER_GAME_AUTOSAVE` enables the preference and its periodic-save
setup. It is independent of `CONFIG_BEHOLDER_CONTINUE_LAST_SAVE`: autosaving
does not require selector continuation, and continuation does not require
autosaving. Waveshare enables both; Sunton keeps both off (#37).
The retired `CONFIG_BEHOLDER_RESUME_ON_BOOT` bundled them; custom defaults
should replace it with both new switches to preserve the old configuration.
Normal builds use a fresh sdkconfig, not a stale generated configuration.
When the project autosave feature is off, the port leaves ScummVM's upstream
autosave defaults and any existing ini value alone (the maintained Sunton
behavior); it does not force the upstream timer off. The feature control
governs the project's native preference and timer/retry/message customization.

- **Camp > Preferences > Game auto save** controls periodic autosaving only (#71 v3). It defaults to **On** and persists as `game_autosave` in the application section of `/scummvm-data/scummvm.ini`. **Off** immediately disables the autosave timer and its success messages. Existing autosaves and manual saves are not deleted, **Save Game** and **Load Game** remain available, and the last-save record still follows every gameplay save. Toggling it no longer changes the record (earlier firmware wrote `save=title`, which now counts as no record). The row uses the native **Preferences** buttons and **On**/**Off** labels; DOS EOB targets have it only when the backend offers the setting, with or without the **Volume** row. Sunton does not offer it.
- ScummVM's own autosave writes Kyra/EOB slot 999. The default period is
  `CONFIG_BEHOLDER_AUTOSAVE_PERIOD_S` (Waveshare: 120 s; upstream: 300 s).
  An explicit `autosave_period` in `scummvm.ini` overrides it.
- EOB only allows saving in its main loop, not in Camp, menus, dialogues or
  the title. Upstream ScummVM then postpones the autosave by 5 minutes. The
  backend sets the transient key `autosave_retry_when_allowed` (vendored,
  see `docs/scummvm-downstream.md`), so a due autosave instead runs on the
  first event poll after saving is allowed again.
- Every file written directly in the save directory goes to
  `<name>.tmp` and is then renamed over the old file. An interrupted write
  keeps the previous autosave and manual saves; a stale `.tmp` is harmless.
- After every successful EOB autosave, including repeated writes to slot 999,
  the player message window shows `Game autosaved`. The backend enables the
  transient `eob_autosave_message` option only with the periodic-autosave
  feature. The message
  uses EOB's existing scrolling message renderer, not a serial log or popup;
  manual saves, deferred attempts and failed writes do not show it. Focused
  SBX tests exercise success, repeat, failure, deferral and option-off paths;
  Greg observed the message on the Waveshare in the EOB1 play check below.

The persistent `game_autosave` key is kept for settings compatibility. It
never changes last-save records or chooses which save to load. The only
interaction with continuation is that a successful periodic autosave is
an ordinary gameplay save, just like a manual save.

Autosave in the Load menu. The periodic-autosave feature also sets the transient
`eob_load_menu_autosave`. When slot 999 holds a readable save, EOB's title
Load and Camp → Load list an "Autosave" row first (the slot counter shows
`AUT/989`); manual saves keep their slot numbers and order below it. Before
the first autosave there is no row, and the Save menu never shows it, so a
manual slot is never consumed or overwritten.

Flash wear: one save of 150 KB or less every 2 minutes on the 8 MiB
LittleFS partition is negligible with wear levelling.

### Selector last-save continuation (#71)

`CONFIG_BEHOLDER_CONTINUE_LAST_SAVE` enables gameplay-save tracking and the
selector's tap-to-continue decision. It never reads `game_autosave` and does
not set the autosave timer, retry or messages. Disabling project autosave
customization at build time or periodic saving in the game's preferences
leaves this feature unchanged.

- After each save is committed during gameplay (manual, any slot, or the
  autosave), the backend records its file name in that game's `/scummvm-data/resume-<game id>` (tmp + fsync +
  rename, skipped when unchanged). Writes made before the engine first allows
  saving, such as EOB's import of original saves, are ignored. The older
  shared `/scummvm-data/resume-save` is still read for its own game until that
  game has a record of its own.
- Every boot waits at the game selector (#71). A tap on a game continues its
  last written save: when the record names a save the engine still lists
  under that slot, the backend sets the transient `save_slot` and Kyra skips
  the intro and main menu and loads it. Without a usable record it loads an
  existing autosave (migration from earlier firmware), or starts normally
  when there is no save. A hold (about 0.6 s) always starts normally. A
  record naming a missing, unreadable or other-target save shows a 2 s notice
  on the splash and opens the title menu (transient `eob_skip_intro`). There
  is no automatic skip after a failed load or crash; hold is the escape. The
  decision table and the expected-versus-observed matrix are in
  [boot-ux.md](boot-ux.md#last-save-and-quit-semantics).

`main/resume_state.c` keeps the compatible `resume_*` API and disk filenames
from #68; it is now solely the selector's last-save policy and record format,
not a periodic-save scheduler. Current backend logs use `last-save:`.
Atomic save replacement in the filesystem remains independent of both
features and applies to manual saves too.

### Quit to title (#68) and selector (#71)

Quit to title. This is `CONFIG_BEHOLDER_QUIT_TO_TITLE`, set to `y` only in
the Waveshare defaults; on the Sunton, Camp → Quit Game restarts into the
game selector (#71). The
backend reports `kFeatureNoQuit`, so the end of a game drops into the ScummVM
launcher. With the option on, the backend sets the transient
`eob_quit_to_title` (vendored), and EOB Camp → Quit Game → Yes ends the main
loop and returns to EOB's main menu in-process: no restart, launcher, intro
or splash. The engine stops sound, restores the title font and cursor, skips
the intro (also for a session that was resumed from a save at start-up) and
sets the transient `eob_returned_to_title`; the backend's event poll then
disarms recording until gameplay allows saving again. The record is kept and
nothing is reloaded; a later tap on the game continues its last save (#71 v3). Load from that menu restores the full game state, as an
in-game load does; Start a New Party (or a party transfer) first releases
level data, reloads item definitions and clears the characters and party
state. Other ways the engine ends with a quit or a return-to-launcher request
(`Engine::shouldQuit()`, which includes an engine's own `quitGame()` request
as well as the event manager's flags) make `engineDone()` restart the
device into the game selector (#71, on both boards; see
[boot-ux.md](boot-ux.md)): the main menu's Quit ("Exit to DOS"), cancelling
the load menu after the party dies, and the global menu's Return to Launcher.
The resume record, saves and the autosave stay on flash. The backend sets the
vendored `eob_skip_intro` only for an unusable last save; other starts that
do not load a save play the intro. The autosave can also be loaded from the
"Autosave" row; the next save committed during gameplay becomes the last save. Engine start-up errors still show ScummVM's error dialog, so a bad
game path cannot cause a restart loop. For those other quits a device restart
is used rather than an in-process engine relaunch because ScummVM clears the transient domain
(game path and options) between engine runs, and a restart gives a fresh
heap through the proven boot path.

### Saving and continuation validation and limits

In SBX, run `python -m unittest -v tests.test_eob_autosave_preference
tests.test_resume_state tests.test_boot_ui` and then both sequential debug
board builds. The preference fixtures run the actual backend default setup
and `engineInit` with all four build-switch combinations; only periodic-save
setup registers the timer/preference and enables retry/messages, and only
continuation attaches gameplay-save tracking and selects a last-save slot.
Runtime fixtures cover manual and autosave recording, tap and hold with
Game auto save Off and On, and toggling without modifying the record.
These off-device checks do not establish EOB2 hardware execution or every
save/restart edge case. Historical device evidence below describes the
firmware tested then, not the current selector policy.

**Feature separation checked off-device (2026-11-29).** Source
`db60b338b8ffa8002ffc36e4d8d9d69a4bcad075` passed 253 host tests in the
pinned SBX, including 46 focused preference/record/selector cases. The
production default-registration and engine-start fixtures passed with both
features off, autosave only, continuation only and both on. The actual
Kconfig parser also accepted all four combinations; the interval resolved
to 120 only with the project autosave feature on. Sequential normal debug
Sunton and Waveshare builds succeeded, with clean vendor inputs. Sunton kept
both features off and its accepted display/performance configuration
unchanged; Waveshare enabled both and retained the 120 s period.
Merged image SHA-256: Sunton
`1f266562847c1539bd3fd5bf010393bd90a39374480fb8dc19cccd3835df2b29`;
Waveshare
`81878a861e8f95fb45fa19973c418d9aab064b19702098fa8604941300a37536`.
App partition headroom was 65% and 64%, respectively.
Logs are in ignored `captures/issue71-independent-{tests,focused}.log` and
`captures/issue71-independent-{sunton,waveshare}-build.log`.
Waveshare serial check (2026-11-29, ESP32-P4 v3.2, MAC e8:f6:0a:e9:7e:ce):
debug source `3a8eba1b0bd159f21b3758646ceb5456448dca7e` (same code as
above plus a defaults comment) passed 253 host tests in SBX. The installed
partition table matched, so only the app was written at `0x10000` (SHA-256
`37c7dfb93af92e6dfb605c42e270789f52e52e82541d982d27ff3d7ba347cd38`,
hash verified); LittleFS saves were not written. After an RTS reset the log
showed the splash build line, `game scan: 1/2 found`, `eob` found and `eob2:
not found on SD card`. The CRC-validated 1280x720 selector capture
(`captures/v4/selector.png`) shows the tip "Tap to continue last save. Hold
to start from title." and the EOB2 missing banner. No tap, hold or save was
injected, so last-save loading with Game auto save Off remains host-covered
only; Greg's earlier general hands-on confirmation stays separate from the
host matrix.

Limits:

- Loss is bounded by the period only while saving is allowed. Time in Camp,
  menus or dialogues postpones the autosave until play resumes, so a restart
  while inside Camp loses everything since the last autosave.
- After loading an older manual save, continuation still points at the newest
  committed save until the next gameplay save (manual or autosave).
- LittleFS rename-over-existing is relied on to replace atomically.

Device loop: build the P4 and flash app-only to keep saves. Serial checks
(`tools.host_device`, an EN reset stands in for a power cut), then one human
check:

1. Play for more than 2 minutes outside menus; reset. The game resumes there.
2. Camp → Quit Game → Yes reaches EOB's main menu in-process (serial uptime
   continues, no boot banner, `resume: returned to the title in-process`);
   reset and it still opens at the main menu.
3. Load at the title shows "Autosave" first; loading it resumes play.
4. Human: unplug or replug USB during play and confirm it resumes nearby;
   note any audio or display hitch during an autosave.

Status: built for both boards and host-tested (`tests/test_resume_state.py`,
`tests/test_eob_save_slots.py`). Serial checks on the Waveshare (2026-11-29,
app-only flash, RTS/EN reset as the power cut, EOB1 DOS/English):

- Every gameplay reset logged `resume: reset reason 1; resuming eob.999
  (slot 999)` at about 3.9 s and reopened the game at the autosaved position.
- Period: a turn made 17 s after a resume was lost by a reset at 60 s; a turn
  made 27 s after a resume survived a reset at 140 s.
- Saving disallowed at the due time: with Camp open from 93 s to 169 s after
  a resume, the turn made before Camp was saved on leaving Camp and survived
  a reset 26 s later. After minutes in the title, character generation and
  Camp, the first autosave ran within 5 s of leaving Camp.
- Camp → Quit Game → Yes originally restarted the device to EOB's main menu,
  about 18 s after the tap (screenshot polling, about 2 s resolution); Greg
  saw a teal screen, bars and the ScummVM splash first, so the quit was made
  in-process (below). A reset at the title logged `resume: last session quit to the
  title; skipping the intro` and reopened the main menu.
- Title Load and Camp → Load listed "Autosave" first, then the manual saves
  in slot order; the Save menu had no Autosave row. Loading "Autosave" after
  a quit restored the autosaved position.
- Found during these checks: EOB's Camp Quit originally reached the launcher
  because `engineDone()` checked only the event manager's flags; it now uses
  `Engine::shouldQuit()`.

Greg's play check (Waveshare, 2026-11-29): unplugging or replugging USB
during play resumed near where he was, and Load at the title listed and
restored "Autosave" first. Both passed.

In-process Camp Quit, serial checks (2026-11-29, app-only flash, SCREENSHOT
PARTY): nine Camp → Quit Game → Yes taps from gameplay (loaded from SCREENSHOT
PARTY, from "Autosave", or resumed at boot) reached the main menu. Each logged
`resume: returned to the title in-process` 0.4-0.5 s after the tap, with ESP
log uptime continuing across the quit (for example 80.6 s before, 88.0 s at
the tap, 101.4 s after) and no ROM or `boot:` banner, reset reason or start-up
`resume:` line in the captures. Title Load → SCREENSHOT PARTY or "Autosave"
then reached gameplay and turning worked, for several consecutive cycles;
heap checkpoints stayed flat (internal free unchanged, PSRAM free within
1 KB). An RTS reset at the returned title logged `resume: last session quit
to the title; skipping the intro`; after loading and an autosave, a gameplay
reset resumed `eob.999` again. Start a New Party after a return opened
character generation with all four boxes empty. Found during these checks:
a session resumed from a save at start-up had not played the intro, so its
first return played it (one cycle's following taps then missed the menu);
the return now skips it. The visible transition is
EOB's own fade to black and back to the title. **Play check passed (Greg,
2026-11-29):** direct Camp → Quit to the title, then loading "Autosave"
from the title.

Still unverified: the intro fix on a resumed-at-start-up session (fixed after
the serial cycles above; Greg's play check did not record which kind of
session he quit from), creating and playing a complete new party after a
return, Return-to-title for EOB2/Darkmoon, the absent row before the first autosave (code path only;
the device already had one), audio or display hitches during an autosave, EOB2/Darkmoon and Kyrandia.

Troubleshooting: each tap in the selector logs one `last-save: <game>:` line
giving the reason it continued a save or started normally (see the table in
[boot-ux.md](boot-ux.md#last-save-and-quit-semantics)). Hold the game's tile
to start without loading a save; Camp → Quit Game returns to the
title without deleting the autosave and logs `last-save: returned to the title
in-process` (no boot lines follow). If a Camp Quit shows boot output instead,
the image was built without `CONFIG_BEHOLDER_QUIT_TO_TITLE` or for a SegaCD
target, which keeps the restart.

Autosave preference follow-up: focused SBX checks exercise the production
setting setter, boot selection, marker updates and autosave scheduler with
stub config/engine interfaces, including persistence, Off with an existing
manual-save resume target, re-enable and continued manual saves. Greg's
Waveshare EOB1 play check passed on 2026-11-28 CST with app-only firmware
`0d94110ea9b` (app SHA-256
`2400cf941df68a187cbbf556f20e80d834e7b789e38e354b72196994dbd82e07`):
with the setting Off, a restart opened the title and the setting remained
Off after manual load; after switching On, `Game autosaved` appeared in the
player message window and a restart resumed the autosaved position.

That check predates #71 v3: Off no longer prevents continuing a save. To
repeat it under v3, use SCREENSHOT PARTY, toggle Off, make a manual save in
an unused slot (never slot 3), reset and tap the game: the manual save loads
and no `Game autosaved` message appears. Toggle On, play for a full period
and confirm the message, then reset and tap: the autosave loads. If the row is missing, confirm the Waveshare
resume-enabled firmware and a DOS EOB target; other engines/platforms do
not expose this native EOB preference.

### Screenshot save (neutral party)

Gameplay, party and save-menu screenshots must come from this save. Greg's
own saves hold personal character names; never capture, publish or commit
screenshots of them. The save is a manual EOB save on the Waveshare's
LittleFS, created and reload-checked on 2026-11-29. The EOB saves were later
gone, so it was recreated by serial-injected touch into slot 3 on 2026-12-22
for the README (#90); the Load menu listed it under the Autosave row:

- Game target `eob` (Eye of the Beholder, DOS/English), manual slot 3, file
  `/scummvm-data/saves/eob.003`, label `SCREENSHOT PARTY`.
- Party: FIGHTER (human male fighter), CLERIC (human female cleric), MAGE (elf
  male mage), THIEF (human male thief), at the level 1 start, facing north.
- It is not the "Autosave" row (slot 999, `eob.999`). Play overwrites the
  autosave every 2 minutes, and it can hold any party.

Select it by its label, not by row position:

1. From EOB's title: **Load Game In Progress > SCREENSHOT PARTY**.
2. During play: **Camp > Game Options > Load Game > SCREENSHOT PARTY**.

Then capture with the shared commands: `tools.host_device screenshot` on the
host and `tools.decode_screenshot` in SBX (see the screenshot loop below).
Navigate freely, but never save over slot 3 or rename it. Loading it makes the
next autosave, and so the next boot's resume, this party; reload Greg's game
or tell him before handing the device back. Load menus also show Greg's save
labels, so crop or avoid them in published images.

If the save is missing, for example after a full merged-image flash
overwrote LittleFS or on the Sunton (which never had it), recreate it:

1. Start a New Party with the four role names above.
2. Choose **Camp > Game Options > Save Game**, select the first **Empty Slot** and name it **SCREENSHOT PARTY**.
3. Update the slot number here.

Never copy names from Greg's saves, and never commit save files.

**EOB2 screenshot save.** Game target `eob2` (Eye of the Beholder II,
DOS/English), manual slot 60, file `/scummvm-data/saves/eob2.060`, label
`SCREENSHOT PARTY`. It holds the same four role names (FIGHTER, CLERIC, MAGE,
THIEF) at the forest start, and was created on 2026-12-22 with Greg's approval
by serial-injected touch (#90). Slot 60 keeps it well away from Greg's EOB2
saves in the low slots. To find it without showing his save names, open the
Save or Load list and tap ▼ ten times before taking any capture. The page then
starts at slot 60.

Saving it pointed EOB2's tap-to-continue at this party. Hold the EOB2 tile to
reach the title and **Load Game In Progress**, and tell Greg if his own EOB2
game needs reloading. Play also overwrites the shared autosave slot
(`eob2.999`) every 2 minutes. To keep Greg's EOB2 autosave, set **Game auto
save** to **Off** before entering EOB2 gameplay. The preference is
application-wide and written immediately, so you can set it from EOB1. Turn it
back **On** from inside Camp, then reset from Camp, where saving is not
allowed. The slot 60 save was made this way, and no EOB2 autosave was written.

### README artwork (#90)

The README uses unmodified, CRC-validated Waveshare captures in `docs/images/`
that show the project's own features. They include the selector, splash,
touch keyboards in both games, swipe pad, automap buttons, Preferences rows and
the Autosave row in the Load menu. Each comes from the screenshot saves above
or the boot screens. One EOB2 scene, `docs/images/eob2-forest.png`, shows the
EOB2 screenshot party at the forest start with the touch arrows. The README
also has a 1280×640 hero banner, `docs/images/readme-banner.png`. Its EOB1
gameplay capture, `docs/images/dungeon.png`, is a banner input and is not
shown on its own. The banner source is
`docs/readme-banner.html`; it uses only the installer artwork and fonts in
`web/` plus `docs/images/dungeon.png`. To regenerate it after changing either,
serve the repository root on loopback and render with desktop Chrome on the
host (no device or SBX needed):

```sh
python3 -m http.server 8767 --bind 127.0.0.1   # in another terminal
"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" --headless=new \
  --disable-gpu --hide-scrollbars --force-device-scale-factor=1 \
  --window-size=1280,640 --virtual-time-budget=3000 \
  --screenshot="$PWD/docs/images/readme-banner.png" \
  http://127.0.0.1:8767/docs/readme-banner.html
```

Stop the server afterwards. Opening the HTML directly from disk may not load
the fonts or SVG symbols. The 2026-12-22 render was byte-identical across two
runs with Chrome on macOS; other Chrome versions may antialias differently.
Check the result by eye: the frame should show the whole game screen and the
caption should fit above the bottom border.

### Opt-in performance profile (#40)

`bash tools/build.sh` (or `BUILD_PROFILE=debug`) remains the default:
`-Og` with assertions enabled. Explicitly select `BUILD_PROFILE=performance`
for `-O2` with assertions disabled (`NDEBUG`). The board-independent
`sdkconfig.performance` overlay contains only these two IDF compiler choices;
it is applied after either board's defaults without selecting any chip,
display, partition or PSRAM settings. Combine it with `BOARD` as needed; it is
not verified on P4 hardware.

Using the same SBX, host revision and dirty-path variables from above:

```sh
sbx exec -e PROJECT_SOURCE_REV="$REV" \
  -e PROJECT_VENDOR_DIRTY_PATHS_JSON="$PROJECT_VENDOR_DIRTY_PATHS_JSON" \
  -e BUILD_PROFILE=performance -w "$PWD" "$SBX" bash -lc \
  'source "$IDF_PATH/export.sh" >/dev/null 2>&1 && bash tools/build.sh'
# Omit BUILD_PROFILE (or set debug) to return to the default.
```

Each invocation removes `build/` and the selected board's two `dist/` outputs, then
generates a fresh `build/sdkconfig` from `sdkconfig.defaults` plus the optional
overlay. A root `sdkconfig`, prior profile or menuconfig edits are not inputs
to this clean helper. Invalid profile names fail before output cleanup.
Output names stay unchanged: preserve the ELF, app, merged image and manifest
under separate ignored `captures/profile-debug/` and
`captures/profile-performance/` directories **before** switching profiles.
Keep the resolved config alongside the image-hash manifest; verify flags in
`build/sdkconfig`, `build/compile_commands.json` and
`build/scummvm-build/build/config.mk` rather than inferring the profile from
the image name.

The ScummVM ExternalProject previously received CMake's language flags but
not IDF's target-level optimization or assertion settings. It now passes the
selected optimization and `NDEBUG` (only when assertions are disabled) to
both C and C++; `--disable-optimizations` prevents ScummVM configure from
appending its independent optimization choice. Debug external archives now
explicitly use `-Og` rather than an unspecified optimization level.
The C compiler and flags are also passed to `make`, since configure does not
persist `CFLAGS`; its C++ flags are recorded in `config.mk`.
RTTI, debug symbols, engine selection, logging and error checks remain
unchanged; this is not ScummVM's broader `--enable-release` mode.

In SBX, run `idf.py -B build size` after each build to report static DRAM/IRAM
used and remaining, and record app and merged-image byte sizes from the
build/manifest. Static linker headroom is not free runtime heap, PSRAM usage
or a performance measurement. Keep the debug profile as the adopted default.
Disabling assertions removes diagnostic checks and can hide invalid states;
the candidate needs Greg's later play testing before adoption. This change
requires no serial access, flash, soak test or strict gameplay scenario.
Hardware speed, runtime memory and stability are unverified.

Off-device evidence (2026-11-28, revision `de8f897b596`, pinned SBX/IDF
v6.1.1): clean performance followed by clean debug builds both succeeded.
The final build returned to debug. All six focused `test_build_tools.py`
tests passed, including default/explicit profile selection with a stale root
config and invalid-profile output preservation. Resolved configs, all 18
project/ScummVM IDF compile commands, external ScummVM C++ flags, C make
flags and compiler response files confirmed `-Og` without `NDEBUG` versus
`-O2 -DNDEBUG`. Both manifests reported clean vendor inputs, and the vendor
tree remained unchanged.

| Bytes | Debug (default) | Performance (opt-in) |
| --- | ---: | ---: |
| App binary | 3,848,320 | 4,025,040 |
| App partition headroom (11 MiB partition) | 7,686,016 | 7,509,296 |
| Merged image | 15,794,176 | 15,794,176 |
| Static DRAM data (`.data` + `.bss`, in DIRAM) | 113,631 | 109,372 |
| Instruction code in shared DIRAM | 60,383 | 50,091 |
| Shared DIRAM total used / headroom | 174,014 / 167,746 | 159,463 / 182,297 |
| Dedicated IRAM used / headroom | 16,384 / 0 | 16,384 / 0 |

ESP32-S3 shares the 341,760-byte DIRAM pool between data and instructions;
its remaining capacity must not be counted twice as separate DRAM and IRAM
headroom. The dedicated 16 KiB IRAM region is occupied in both builds;
additional instruction space is accounted for in DIRAM. Total static
instruction usage (DIRAM code plus dedicated IRAM) is 76,767 versus 66,475
bytes. Performance frees 14,551 bytes in the shared pool but grows the app
by 176,720 bytes (about 4.6%). The merged length stays fixed because of the
partition offsets and LittleFS image, not because app sizes are equal.

Merged-image SHA-256:
debug `26d345dcc3b4f10c352ed092aae96350442ec6b8dfcfe4e93e28609f2a0a3ec1`;
performance `fea63c1bf59d44dfbbee83b7123ca61eb363cccfc8993314c71827fe9d47e4c3`.
No device was accessed and neither candidate was flashed or play-tested.

### Manifest and vendored source provenance

The manifest hashes regular files and symlink targets, includes executable modes, and identifies vendor edits by path. Its project source digest excludes generated top-level `build/`, `dist/`, `captures/`, and local game-inspection data, but it does not exclude nested source directories named `build`. The ESP32 component configures and compiles ScummVM out of source under `build/scummvm-build/`; repeated builds must leave `third_party/scummvm` unchanged. Its ExternalProject does not rerun after vendor edits in an incremental `idf.py build`, so test vendor edits with `tools/build.sh`, which rebuilds from clean; pass the host-derived dirty paths so the manifest is accurate.

ScummVM subtree build evidence (2026-11-24, pinned SBX, revision `01a00e2eceefa65f0da3a7dc5d38091bcbb07ff5`): the worktree build produced merged image SHA-256 `f1444cea23472dba11f6d7326d0a96b03503695db48d352ec42edd541ffaa906` (15,794,176 bytes; app `0x438830` bytes, 62% of the smallest app partition free) with `scummvm.dirty: false` and vendor `source_tree_sha256` `ff367cffcda2e05949d436acff4ea72b117193822ecb2251b0d5735458a388dd`. Afterwards `git status --ignored -- third_party/scummvm` was empty. A fresh `git clone --no-local` of the branch built in a separate SBX without any separate ScummVM checkout or upstream fetch and recorded the same clean vendor hash; the clone's `.git` was about 276 MiB, and `third_party/scummvm` was about 552 MiB. A temporary `#pragma message` added to `engines/kyra/engine/kyra_v1.cpp` appeared in the rebuild log; the manifest reported `dirty: true`, that path, and a different vendor hash, after which the edit was reverted. Builds with different source revisions or the deliberate vendor edit had different image hashes; byte reproducibility for repeated clean builds of identical sources was not established. This earlier image was not flashed; a later subtree app was checked on the device as described below.

After merging #27 into the migration branch, the pinned SBX build at `39676cc8f63beb8ce97bdd107ec84b447f3dd172` produced merged image SHA-256 `27868932fd8618bb6cd0a9b722a6cfbc6b1271caa255ec02d9fdd63e8ee27f69` and app SHA-256 `b2e9fb830b60eb0386e44ae6560295203e32159b7a7db6590c428b12d979adbf`. The app was `0x43e6c0` bytes (61% of the smallest app partition free); the manifest recorded the same clean vendor hash and no game data, and the vendor tree remained unchanged. All 43 unit tests passed. This combined image uses a 230400-baud console and has not been flashed or checked on the device.

The app builds only Kyra's EOB subengine, disables full-engine detection and the unused MT-32 emulator, and uses a null mixer. The startup scanner is restricted to Kyra EOB1 under `/sdcard/games`; SD access refuses writes. The LittleFS image contains only `kyra.dat`. Never stage or commit game files or copy them into source, build inputs, firmware, or CI.

All builds, tests, and screenshot decoding/conversion run in SBX. For a raw screenshot-frame capture shared in the worktree:

```sh
sbx exec -w "$PWD" "$SBX" bash -lc \
  'source "$IDF_PATH/export.sh" >/dev/null 2>&1 && python -m tools.decode_screenshot captures/screen.frames captures/screen.png'
```

The output suffix selects the format: `.png` writes an 8-bit RGB PNG and `.bmp` writes the original 24-bit BMP; any other suffix is rejected before decoding. Both use the same RGB565-to-RGB888 conversion and only the Python standard library. The decoder writes an image only from a complete, CRC-checked RGB565 transfer; it does not fabricate a screenshot when the capture is incomplete. Use this shared tool for every capture-to-image conversion. Do not write ad-hoc BMP-to-PNG or frame decoders under `captures/`; if a reusable screenshot helper is missing, add it to `tools/` with host tests and document it here.

For an existing project-generated BMP, convert without recapturing:

```sh
sbx exec -w "$PWD" "$SBX" bash -lc \
  'source "$IDF_PATH/export.sh" >/dev/null 2>&1 && python -m tools.bmp_to_png captures/screen.bmp captures/screen.png'
```

`tools.bmp_to_png` uses only the standard library and reuses `tools.serial_protocol.screenshot_png`, not a second PNG encoder. It accepts only the project screenshot BMP format: a 54-byte header with a 40-byte BITMAPINFOHEADER, bottom-up uncompressed 24-bit BGR rows with four-byte padding, dimensions up to 1280 in each dimension, no palette, and exact file/image sizes. It losslessly recovers RGB565 from the project's rounded RGB888 channels; any color outside those exact quantization levels is rejected rather than changed. This is not a general BMP converter: top-down, compressed, paletted, truncated, inconsistent-size, and non-project-color BMPs fail with a nonzero exit and an explicit error. The source is unchanged; input and output must be different paths, and successful conversion overwrites the destination. Validation failures create no new output and leave an old destination untouched, so use fresh names.

Conversion verifies BMP structure and pixel compatibility only, **not capture CRCs, firmware provenance, or physical-panel stability**. It writes no validation sidecar and does not copy BMP metadata. Prefer the original `.frames` and the validated decoder when available. For a rejected BMP, use its original `.frames` or recapture; do not edit headers or pixels to bypass validation. No device access or package installation is needed for offline conversion. Keep captures local unless approved for publication, and never copy game files into the repository.

The BMP conversion command is verified in pinned SBX with synthetic odd-width rows, explicit PNG pixel colors/row order and chunk CRCs, every RGB565 color round-tripped exactly, and invalid-input/no-new-output cases. No hardware observation was performed. Reproduce the focused checks from the worktree root:

```sh
sbx exec -w "$PWD" "$SBX" bash -lc \
  'source "$IDF_PATH/export.sh" >/dev/null 2>&1 && python -m unittest discover -s tests -p "test_bmp_to_png.py" -v'
```

For each hardware candidate, preserve the ELF and manifest before rebuilding (both are
generated build artifacts, not game data), and decode backtraces in SBX after capturing:

```sh
sbx exec -w "$PWD" "$SBX" bash -lc \
  'source "$IDF_PATH/export.sh" >/dev/null 2>&1
   mkdir -p captures/run-1
   cp build/esp_of_the_beholder.elf captures/run-1/firmware.elf
   cp dist/esp-of-the-beholder-sunton.json captures/run-1/firmware.json'
# Capture on the host using --manifest captures/run-1/firmware.json.
sbx exec -w "$PWD" "$SBX" bash -lc \
  'source "$IDF_PATH/export.sh" >/dev/null 2>&1
   python -m tools.decode_backtrace captures/run-1/boot.raw captures/run-1/firmware.elf \
     --output captures/run-1/backtrace.txt'
```

The decoder extracts PC:SP pairs from `Backtrace:` lines, including failed
allocation reports, and uses the bundled Xtensa `addr2line`. It writes a text
file, reports when no frames exist, and fails on a missing ELF or tool. Match
the ELF and manifest to the flashed image; decoding against a later build is
misleading.

## 3. Host-only USB commands

Only USB probing, flashing, raw capture, and protocol I/O run on the host. Install the small host dependencies in a host Python virtual environment outside the worktree so they do not contaminate the source-tree hash:

```sh
python3 -m venv "$HOME/.venvs/esp-beholder-host"
. "$HOME/.venvs/esp-beholder-host/bin/activate"
python -m pip install -r requirements-host.txt
```

Find the actual host serial port without assuming its name; if more than one device could be the board, establish its identity before writing. A read-only `python -m esptool --chip esp32s3 --port "$PORT" flash_id` checks the chip and flash size but resets the device and does not identify the PCB. Set `PORT` to the verified endpoint, for example:

```sh
PORT=/dev/cu.usbserial-EXAMPLE
python -m tools.host_device --help
```

The flash command is deliberately gated:

```sh
python -m tools.host_device flash --port "$PORT" \
  --confirm-layout-write
```

It writes the bootloader, partition table, app, and bytes between those segments; the intervening `0xFF` can erase existing NVS/settings. Greg has authorized these writes, full erasure, and partition changes on his dedicated Sunton development board without repeated approval. Confirm its identity first if ambiguous; obtain appropriate approval before destructive writes to other devices. This authorization does not cover formatting or deleting an SD card or game files. The explicit command-line confirmation remains a safeguard against accidental layout writes.

The flash tool checks target, no-game-data flag, image length and hash against the sidecar before invoking esptool; it does not prove which physical device is connected. Host esptool 4.7.0 requires the compatible `write_flash` spelling used by the tool; the bundled 5.6.0 also works. A missing dependency should be installed with the host requirements, not by downgrading the IDF toolchain.

### App-only flash when preserving saves

When the partition map is unchanged, flashing only the app avoids erasing NVS and LittleFS, including `/scummvm-data/saves`. Identify the dedicated board and ensure exclusive ownership first. Read its partition table on the host into a new capture directory, then compare it and verify the app, layout, manifest and current source in SBX:

```sh
mkdir -p captures/run-1
python3 -m esptool --chip esp32s3 --port "$PORT" --baud 115200 \
  read_flash 0x8000 0xc00 captures/run-1/installed-partition-table.bin
REV=$(git rev-parse HEAD)
sbx exec -e EXPECTED_REV="$REV" -w "$PWD" "$SBX" bash -lc '
set -eu
source "$IDF_PATH/export.sh" >/dev/null 2>&1
cmp captures/run-1/installed-partition-table.bin build/partition_table/partition-table.bin
python -c "
import hashlib, os, sys
from pathlib import Path
from tools.host_device import load_manifest
from tools.write_manifest import source_tree_sha256, scummvm_source_tree_sha256
sys.path.insert(0, os.path.join(os.environ[\"IDF_PATH\"], \"components/partition_table\"))
from gen_esp32part import PartitionTable
table = PartitionTable.from_binary(Path(\"build/partition_table/partition-table.bin\").read_bytes())
table.verify()
parts = {p.name: p for p in table}
f, d = parts[\"factory\"], parts[\"scummdata\"]
if (f.type, f.subtype, f.offset, f.size) != (0, 0, 0x10000, 0xb00000) or (d.type, d.subtype, d.offset, d.size) != (1, 0x83, 0xb10000, 0x400000):
    raise SystemExit(\"Unexpected app or LittleFS partition; do not flash\")
image = Path(\"dist/esp-of-the-beholder-sunton.bin\")
m = load_manifest(image, Path(\"dist/esp-of-the-beholder-sunton.json\"))
app = Path(\"build/esp_of_the_beholder.bin\").read_bytes()
if not app or ((len(app) + 4095) // 4096) * 4096 > f.size or image.read_bytes()[f.offset:f.offset + len(app)] != app:
    raise SystemExit(\"App does not fit or does not match the manifested image\")
if m[\"source_revision\"] != os.environ[\"EXPECTED_REV\"] or m[\"source_tree_sha256\"] != source_tree_sha256() or m[\"scummvm\"][\"source_tree_sha256\"] != scummvm_source_tree_sha256():
    raise SystemExit(\"Manifest does not match current source; rebuild before flashing\")
print(\"Partition map and manifest match; source=\", m[\"source_revision\"], \"app bytes=\", len(app), \"sha256=\", hashlib.sha256(app).hexdigest())
print(\"ScummVM dirty:\", m[\"scummvm\"][\"dirty\"], \"paths:\", m[\"scummvm\"][\"dirty_paths\"])
"
'
```

Inspect the printed source and dirty-state identity; do not proceed if any check fails. For this verified layout, write **only** the app on the host:

```sh
python3 -m esptool --chip esp32s3 --port "$PORT" --baud "${ESPTOOL_BAUD:-460800}" \
  write_flash 0x10000 build/esp_of_the_beholder.bin
```

Esptool verifies the write; record its result and baud. If connection or verification fails, retry at 115200. Do not fall back to the merged image or rewrite the partition table when preserving saves. App-only flashing avoids LittleFS writes during the flash, but the running firmware can write its configuration and saves: do not import or overwrite a save without appropriate permission. The SD remains read-only.

All host commands require `--port`. Runtime serial commands (`monitor`, `screenshot`, `tap`, `press`, `drag`, `key`, `text`, `memory`) use `--baud`, defaulting to `ESP_SERIAL_BAUD` or 230400. Flash uses a separate `--baud`, defaulting to `ESPTOOL_BAUD` or 115200. These rates are independent: match runtime commands to the installed firmware, and do not infer runtime reliability from a successful flash. `flash` accepts `--image` and `--manifest` overrides; `screenshot` accepts `--manifest`, `--raw`, and requires `--output`. Output paths are overwritten. Use each subcommand's `--help` for its complete interface.

Capture a bounded boot/runtime log. The optional manifest must identify firmware independently known to be installed, not merely the latest build. The output is raw UART plus a `.json` timestamp, count and SHA-256 sidecar; no manifest is recorded if omitted.

```sh
python -m tools.host_device monitor --port "$PORT" --seconds 15 --reset \
  --output captures/boot.raw --manifest dist/esp-of-the-beholder-sunton.json
```

The optional `--reset` holds DTR at the run-mode level and pulses RTS using esptool's hard-reset sequence immediately before capture, so startup logs are not missed; the sidecar records whether it was requested. `--seconds 0` captures until interrupted. Only one program can own the serial port at a time; stop the monitor before issuing other commands. Inspect captured data in SBX, for example:

```sh
sbx exec -w "$PWD" "$SBX" bash -lc \
  'source "$IDF_PATH/export.sh" >/dev/null 2>&1 && grep -aE "source=|psram|touch|SD|ready" captures/boot.raw'
```

### On-demand memory diagnostics (#41)

Gameplay event polling no longer runs a heap checkpoint every ten seconds. Startup and lifecycle checkpoints (`before-scummvm-task`, `backend-ready`, `engine-start`, GUI and engine-data opens) and the first-eight `ALLOC_FAIL` backtraces remain available. No periodic replacement task or timer is installed.

With device access authorized, identify the correct serial port and ensure exclusive ownership, then request **one** checkpoint on the host:

```sh
python -m tools.host_device memory --port "$PORT" \
  --log-output captures/memory-01.raw
```

`--port` and `--log-output` are required; `--baud` defaults to `ESP_SERIAL_BAUD` or 230400 and must match the installed firmware. The command sends an empty-payload `MEMORY` frame (opcode `0x12`). The serial task runs `memory_checkpoint("requested")` directly, not through the gameplay input queue, and sends ACK only after logging completes. The raw output file is overwritten and includes UART logs and the framed reply; it has no manifest or validation sidecar. Inspect it in SBX:

```sh
sbx exec -w "$PWD" "$SBX" bash -lc \
  'source "$IDF_PATH/export.sh" >/dev/null 2>&1 && grep -a "memory: requested" captures/memory-01.raw'
```

Logs report free bytes, largest free block and summed per-heap minimum-free bytes for internal, DMA, PSRAM and RTC RAM, plus allocation failures and **the serial task's** stack high-water bytes (startup checkpoints describe their calling task). Capability groups overlap; totals are not additive and low-water sums are not an exact simultaneous global minimum. Explicit heap walks still take locks and UART time and may perturb gameplay; request them sparingly, never in an automatic monitoring loop. The command does not reset, flash, inject input, or write game data. Older firmware rejects opcode `0x12`; the host reports that error without retrying or enabling periodic diagnostics. A missing endpoint callback or a nonempty request also returns an explicit error.

Off-device checks cover one-shot execution before ACK, malformed/unavailable requests, log capture and older-firmware rejection using the portable endpoint and mocked serial transport. Physical timing and gameplay impact remain unverified; Greg will check a short play session later. No device access, soak test or strict multi-phase scenario is required for this change.

Request the compressed-preferred full-panel screenshot on the host and decode it straight to PNG in SBX; this is the one-command capture-to-PNG loop for agents and reviewers. Use a fresh pair of filenames for each attempt, so a failed decode cannot be confused with an older image. Use `--raw` only for raw-path diagnostics. For gameplay or party scenes, first load the neutral [screenshot save](#screenshot-save-neutral-party):

```sh
python -m tools.host_device screenshot --port "$PORT" \
  --output captures/screen-01.frames &&
sbx exec -w "$PWD" "$SBX" bash -lc \
  'source "$IDF_PATH/export.sh" >/dev/null 2>&1 && python -m tools.decode_screenshot captures/screen-01.frames captures/screen-01.png'
python -m tools.host_device screenshot --port "$PORT" --raw \
  --output captures/screen-raw.frames
```

The host reads the UART in 4096-byte batches and writes the raw protocol stream plus a sidecar with the selected manifest, byte count, wire format, transmitted image bytes, expected decoded-image CRC, and request-to-capture time. A sidecar is not proof of the installed firmware; match its revision to an independently captured boot log. The host waits for `SCREENSHOT_END`; the SBX decoder then verifies frame CRCs, dimensions, sequence, chunk order/contiguity, exact decoded length, zlib bounds/termination, and full decoded-image CRC before writing the PNG or BMP and its `<image>.json` request-to-validated-artifact timing sidecar (for example `screen-01.png.json`). A saved `.frames` file that the decoder rejects is not a screenshot. Retry both commands with new names such as `screen-02.frames` and `screen-02.png`; the tools do not automatically retry or remove an old image when a later decode fails. There is no protocol retransmission, and repeated attempts may also fail.

On the issue #4 candidate (ESP-IDF 6.1.1, firmware source revision `16a0b939edc69c99350f9d085b3481f28d8783ea`, merged-image SHA-256 `9d819d5c8a7918d4a78338fdb5a27492a0930ed65a52d2435d26fa7b338cf734`), 10 CRC-validated 800×480 captures at 230400 baud covered the save-import prompt, intro/logo, title menu, character generation/party screen, dungeon, and camp overlay. Request-to-validated-artifact latency was 1.920–5.215 s (median 4.779 s; nearest-rank p95 5.215 s); nine of ten exceeded 2 s. The fastest frame was a highly compressible 6,795-byte save prompt; representative 68–77 KB character/dungeon frames took 4.78–5.21 s. Ten validated artifacts required 11 attempts: the decoder rejected one noncontiguous/corrupt transfer, and a fresh capture validated. Subsequent repeated captures on this same firmware added six valid attempts; combined 230400 evidence is 16/17, not fault-free. At 460800 baud, 18 of 23 attempts validated; the 16 valid captures after excluding the first two samples that included host/SBX handoff delays took 2.502–4.208 s (median 3.454 s). The 460800 and 230400 series used different firmware images and unequal scenes/sample counts, so this is not a controlled comparison. The valid 460800 captures were faster, but its five rejected transfers make it the less reliable observed choice. Greg later confirmed that roughly 4–5 seconds for a complete full-frame capture is acceptable if the selected UART rate is reliable; the original 1–2 second target is superseded. The current 230400 setting is a conservative choice based on the observed lower failure count, not a proven error-free rate. At 921600, console output was unreadable and no screenshot validated; a 1 Mbaud log probe was also unreadable. Runtime 1.5/2 Mbaud were not tested. If a capture is rejected, the decoder reports an error rather than accepting a partial image; retry it. Do not describe 921600/1 Mbaud as supported.

**Developer-loop follow-up (2026-11-24):** On the same `16a0b939` image at 230400 baud, five of five save-import dialog captures validated (image CRC `228116ec`), but only one of five dungeon captures during physical input and three of five with no touch validated. The no-touch game was still under attack; it was not a static scene. The four validated dungeon captures took 4.441–4.942 s from request to `SCREENSHOT_END` (median 4.670 s), with 66,140–68,716 encoded bytes and image CRCs `ed15911b`, `69c60c3f`, `7b7b1310`, and `ef4e70fd`. The decoder also verified each accepted frame's CRC. These are capture times, not request-to-validated-BMP times; decoding was performed later. The previously measured representative request-to-validated times above remain the relevant end-to-end baseline. Byte loss can therefore make the manual-retry workflow unpredictable, especially in active gameplay; no reliability rate is guaranteed. The underlying transfer loss is tracked in [issue #28](https://github.com/gregose/esp-of-the-beholder/issues/28).

Two experimental UART changes were measured and reverted rather than shipped: waiting for each frame's TX FIFO to drain (source `f4db387b60b8ed3bf01621e3f3335bd27a951f27`, merged-image SHA-256 `5b56d6671b35aea94aabdd8f87ce4ec0b148bd9a48447ca1206190687efbacb6`) validated five of five title captures and eight of ten dungeon captures during physical input; also routing console output through the UART driver (source `06bbe240c8c20c288e15feb541dd61189a7005c8`, merged-image SHA-256 `5cbee39af30b5d06ca2437e15418abd49b44aab80b19c4f4053ca16691512c28`) validated eleven of fifteen active-input dungeon captures. On the latter, the eleven valid requests took 4.226–4.753 s to capture (median 4.304 s), with 64,035–65,740 encoded bytes. All four rejected captures had noncontiguous chunks. Corrupted frames contained missing bytes, sometimes near logs, but removing the logs did not restore them; the loss source remains unknown. These small, differently timed series do not establish that either change fixes transport reliability.

Physical touch was reported to move the game during earlier capture batches. In a separate automated test on the shared-driver candidate, down/up commands sent about two seconds into each capture were all acknowledged only after `SCREENSHOT_END`; the serial endpoint handles screenshot requests synchronously. Physical-input progress and queued serial input are distinct, and neither framebuffer CRCs nor these acknowledgments establish stable panel scanout.

| Scene | Encoded payload bytes | Request to validated BMP (s) | Decoded image CRC-32 |
|---|---:|---:|---|
| Save-import prompt | 6,795 | 1.920 | `228116ec` |
| Intro/logo | 22,783 | 2.668 | `ba47fd47` |
| Title menu | 60,001 | 4.220 | `828fb5a6` |
| Character-generation screen | 75,069 | 4.984 | `34ae1ad6` |
| Character stats | 76,705 | 5.158 | `53f35fd9` |
| Completed party | 77,442 | 5.215 | `d1e0d924` |
| Dungeon | 68,627 | 4.780 | `9033e69e` |
| Camp overlay | 46,818 | 3.665 | `10cc7a2a` |
| Dungeon after closing overlay | 68,627 | 4.786 | `9033e69e` |
| Dungeon after moving forward (retry) | 69,415 | 4.777 | `d4475457` |

An offline SBX codec comparison used the exact 10 validated RGB565 frames above. Raw totaled 7,680,000 bytes; zlib level 1 totaled 572,282 bytes (68,627-byte median), zlib level 6 totaled 305,922 bytes (36,478-byte median), and pixel RLE with 16-bit run lengths totaled 2,221,128 bytes (268,372-byte median). Host-side median encode times were 2.17 ms for zlib-1, 8.54 ms for zlib-6, and 33.51 ms for the Python RLE implementation; these CPU timings do not predict ESP32 cost. The firmware uses `Z_BEST_SPEED` (zlib level 1). Level 6 saves about 32 KB per median frame, or 1.40 s of payload-only wire time at 230400 baud, but its device-side encode cost was not measured. Level 1 remains the implemented codec; an on-device level-6 comparison is not required by the revised 4–5 second acceptance.

Device logs for the 230400 captures report 420–643 ms compression and 55–130 ms display-lock/snapshot-copy duration (median 102 ms); internal free heap stayed at 122,479 bytes before/after. Free PSRAM at compression peak was at least 808,248 bytes and returned to roughly 2.38–2.52 MB after cleanup. The screenshot contains the complete 800×480 RGB565 panel, including the dungeon UI, cursor, borders and overlay. These measurements establish the bounded copy hold and successful game navigation between captures, not continuous render/input progress during the transfer.

**Physical-panel observations around 00:34 CST:** The boot log captured at 00:31:46 CST identifies the then-installed 460800-baud image: source revision `16d6825bc3ff2225e1cad8a4f72b09cfbc58c6ec`, merged-image SHA-256 `433329aa47e81fe6f9311938641255c760f486d89aedd4ebad9f547a0bbe7f3f`. The initial save/import dialog was captured at 00:32:26 CST (decoded-image CRC-32 `228116ec`); nearby CRC-validated captures started at 00:33:56 (`56681f4b`) and 00:34:44 (`564ab77c`). Greg reports shift/wrap while the initial dialog was being captured, more rightward shift/wrap and rapid vertical jitter around 00:34, normal rendering after the game booted, and similar drift during gameplay. The capture sidecars identify nearby framebuffer images but do not synchronize the physical observation to one exact frame. Greg also reports the session screenshot rendered correctly without the physical artifacts. The later 230400-baud capture series (00:52–00:57 CST) is not contemporaneous with those reports.

**Current 230400-baud physical repeat test (2026-11-19):** On the installed image identified above (merged-image SHA-256 `9d819d5c8a7918d4a78338fdb5a27492a0930e65a52d2435d26fa7b338cf734`), three full-panel screenshots of the current in-game screen started at 01:10:52, 01:10:56, and 01:11:01 CST. All decoded to 800×480 with CRC-32 `c670dec8` and 67,973 encoded bytes. Greg initially reported no physical artifact during that set, then reported scrambling/shift after his response and rebooted the device. After reboot, he returned to the initial save/import dialog; three captures at 01:13:29, 01:16:16, and 01:16:35 CST all decoded to the same dialog (CRC-32 `228116ec`, 6,795 encoded bytes). Greg later clarified that a brief (~1 second) rapid horizontal shift/wrap/jitter occurred during one of the recent screenshots, but he cannot identify which request. Thus the framebuffer stayed CRC-valid while a transient physical artifact was reported during the screenshot sequence; the exact capture and causal relationship are unconfirmed.

No host-injected input or game navigation occurred between the three in-game captures and Greg's post-capture report; the intervening reset was user-initiated. The post-reboot monitor sample at 01:14:07 CST contained only runtime memory lines (device uptime 113.057 s). A later monitor sample at 01:17:59 CST reported `presented=3300 frame_callbacks=10955 timeouts=1` at device uptime 342.947 s, followed by memory figures. That timeout count is cumulative, has no timestamp for the individual timeout, and cannot be correlated to the visual artifact; neither monitor sample contained an explicit frame-sync warning or swap-recovery line. This evidence is being tracked with [issue #6](https://github.com/gregose/esp-of-the-beholder/issues/6), which owns sustained physical-display stability. No display fix was started in this screenshot branch.

**Physical-panel follow-up (2026-11-24):** Greg reported no visible panel artifact during the original-image dialog and dungeon batches, and brief jitter during the experimental TX-drain dungeon batch. He also reported shifting at boot on the experimental image, with the logo shifted after a cold reboot but the game boot not shifted. A saved log from the shared-driver candidate recorded a frame-sync timeout at 3.157 s of uptime; no synchronized observation ties it to a visible event. Restoring the original app likewise logged one timeout at 3.227 s. These human reports, framebuffer validation, and boot logs are separate observations; capture causation is not established. Track further display work in [issue #6](https://github.com/gregose/esp-of-the-beholder/issues/6).

The old raw path remains available: raw 800×480 RGB565 is 768,000 bytes, with a 66.7-second 8N1 wire-time floor at 115200 baud. The transfer no longer retains the display framebuffer for the wire send; it copies to a PSRAM snapshot under the display lock, then releases that lock. A compressed transfer uses one zlib stream only when smaller than raw; otherwise the device sends raw format. Older firmware that rejects the compressed-request opcode is retried once with the legacy raw request. Runtime UART is configured separately from esptool's flash baud.

Inject inputs with the host client. Coordinates are screen pixels (`x` 0–799, `y` 0–479), keycodes are unsigned 16-bit integers, and text is 1–256 UTF-8 bytes with no NUL. The `--log-output` option captures raw replies and device logs (including binary frames) while the command executes and for one second afterward; it overwrites the named file and does not add a build-identity sidecar.

```sh
python -m tools.host_device tap --port "$PORT" --log-output captures/tap.raw 120 120
python -m tools.host_device drag --port "$PORT" --log-output captures/drag.raw 200 200 250 230
python -m tools.host_device key --port "$PORT" --log-output captures/key.raw 97  # lowercase a
python -m tools.host_device text --port "$PORT" --log-output captures/text.raw 'AB'
python -m tools.host_device text --port "$PORT" 'GREG'
python -m tools.host_device key --port "$PORT" 13  # Enter
sbx exec -w "$PWD" "$SBX" bash -lc \
  'source "$IDF_PATH/export.sh" >/dev/null 2>&1 && grep -a "input source=injected" captures/{tap,drag,key,text}.raw'
```

An ACK means the input queue accepted the event, not that it was consumed or acted on. Text is expanded to key-down/up pairs for ScummVM; keycodes are its `Common::KeyCode` values (Enter 13, Backspace 8, Escape 27). See [serial-protocol.md](serial-protocol.md) for character limits. Check the `input source=injected` consumer log or compare decoded framebuffer captures. Record the installed source revision from boot separately. The one-second log window is bounded and may miss delayed events; a missing consumer log is not proof of success.

`tap` sends down then up, `drag` sends down, one move, then up, and `key` sends press then release. `text` sends one UTF-8 payload. These are smoke-test inputs, not a general gesture recorder. The shared framing and decoder implementation is `tools/serial_protocol.py`; its wire limits, status codes, CRC and screenshot format are specified in [serial-protocol.md](serial-protocol.md).

For **physical** verification, run bounded `monitor`, ask a person to tap and drag while it is active, then inspect `input source=physical` down/move/up logs in SBX. Ask them separately whether the physical panel is stable. Keep these observations distinct from synthetic injection and framebuffer screenshots. The SD smoke test reports whether `games/` can be read using an adapter that rejects every disk write; it never formats the card or copies game files. A successful directory check is not a game boot test.

## Touch controls (#7)

The full spec, choices and verification status are in [touch-controls.md](touch-controls.md). Touch mode is on when the backend reports `kFeatureTouchscreen`, which the firmware does. The ConfMan key `eob_touch_controls=false` turns it off; desktop ScummVM can turn it on with `eob_touch_controls=true`, where the left mouse button stands in for a finger.

### Gesture guide (player)

| Where | Gesture | Result |
|---|---|---|
| Hand | Tap | Use the item: attack, fire, cast menu, drink, read; an empty hand punches |
| Hand | Long-press (450 ms) | Pick the item up onto the cursor; the next tap places it |
| Hand, item on cursor | Tap | Place or swap the item |
| Face | Tap | Open the inventory |
| Face or name strip | Long-press | Start a place swap; tap another character to complete it, or the same one or empty panel to cancel |
| Movement arrow | Tap / hold | Move once; holding repeats after 350 ms, every 250 ms (steps) or 400 ms (turns) |
| Swipe pad (optional) | Swipe up / down / left / right | One step forward / back or one quarter-turn, with a brief flash (set **Camp > Preferences > Movement** to **Swipe pad**); see [Swipe pad check](#swipe-pad-check-33) |
| Compass | Tap | Open the full-screen automap (when ScummVM's `automap` option is on); Up, Down and Back buttons on its left; see [Compass automap check](#compass-automap-check-70) |
| Anywhere | Extra fingers | Ignored; only the first finger counts, and there is no two-finger right click |

The arrows answer in invisible areas covering the whole compass block (game x 0–67, y 121–175), including the panel's left border. In touch mode there is no pointer unless an item is held. Movement beyond 8 game pixels cancels a tap or long-press.

Tunable ConfMan keys (compiled-in defaults; device persistence is #11): `eob_touch_longpress_ms` 450, `eob_touch_move_tolerance` 8, `eob_touch_repeat_delay_ms` 350, `eob_touch_repeat_step_ms` 250, `eob_touch_repeat_turn_ms` 400, `eob_touch_swipe_distance` 20, `eob_touch_swipe_max_ms` 1000, `eob_touch_pad_flash_ms` 250; `eob_touch_move_pad` (false) is set from Preferences and saved.

### Touch controls device loop

**Status:** Bounded serial-injected checks ran on the Sunton; physical touch,
desktop and EOB2 checks remain open. See
[touch-controls.md](touch-controls.md#implementation-status-v1-2026-11-24)
for the tested behaviors and gaps.

The firmware starts ScummVM with `--debugflags=Touch`, so engine touch
decisions go to the serial log as `eob-touch: ...`. The messages are listed in
[touch-controls.md](touch-controls.md). With a party in the dungeon and a weapon
in the first top hand, for example, set `MANIFEST` to the verified flashed
firmware's manifest. These actions change the game in memory; do not overwrite
a save without permission.

```sh
python -m tools.host_device press --port "$PORT" --hold-ms 200  --log-output captures/hand-tap.raw   573 43
python -m tools.host_device press --port "$PORT" --hold-ms 700  --log-output captures/hand-long.raw  573 43
python -m tools.host_device press --port "$PORT" --hold-ms 200  --log-output captures/hand-place.raw 573 43
python -m tools.host_device press --port "$PORT" --hold-ms 1600 --log-output captures/forward.raw    98 317
python -m tools.host_device tap   --port "$PORT" --button right --log-output captures/right.raw 573 43
python -m tools.host_device screenshot --port "$PORT" --manifest "$MANIFEST" --output captures/touch.frames
sbx exec -w "$PWD" "$SBX" bash -lc \
  'set -eu
   source "$IDF_PATH/export.sh" >/dev/null 2>&1
   grep -aq "hand char=0 slot=top tap -> use" captures/hand-tap.raw
   grep -aq "hand char=0 slot=top long-press -> pickup" captures/hand-long.raw
   grep -aq "hand char=0 slot=top held -> place" captures/hand-place.raw
   grep -aq "arrow forward repeat n=1" captures/forward.raw
   python -m tools.decode_screenshot captures/touch.frames captures/touch.png'
```

- **Inputs:** `x y` are panel pixels and `--hold-ms` is 0–10000; the hold is validated before the port opens.
- **Coordinates:** convert game pixels to panel pixels from the panel fit (`panel_fit_rect`), not fixed constants. On the Sunton that is panel = (16 + 2.4·gx, 2.4·gy). The examples above are the first character's top hand at game (232,18) and the forward arrow at game (34,132). Another board has a different fit.
- **Outputs:** raw replies and device logs, recorded during the hold and for one second after it. `MANIFEST` must name the manifest for the independently verified flashed firmware. The shared decoder checks frame ordering and CRC before producing PNG.
- **Expected:**
  - A 200 ms press logs `tap -> use`; a 700 ms press logs `long-press -> pickup`.
  - A 1600 ms press on forward logs `arrow forward press`, then `repeat n=1` and later repeats while the party can walk, and finally `stop ... released` or `blocked`.
- **Limits:**
  - Injected `TOUCH` frames bypass the GT911 gesture recogniser, so they test engine timing, not the physical tap path.
  - The host bounds each blocking log read by the time remaining before release. Serial-injected holds still include UART, scheduling and queue latency; they are not precise physical contact measurements.
  - The one-second tail can miss late lines.
  - The game must already be in the dungeon with a party.
  - Long screenshots lock the framebuffer and delay queued input; don't capture during a timed press.
- **Human step:** Greg's §7.2 playtest is about feel only, including that a second finger on the panel does nothing.

**Device evidence (2026-11-24):** The flashed app came from source revision
`c117a087cf116b662e5dd1486e80e833aa3d765a`, app SHA-256
`4665048d9009ab6e5e081560d585572b630aa2a979d1ab15c6af235aaaee28d7`;
its merged-image manifest records SHA-256
`c4058efaf55c6c7c8f929fc46eb3ecc9342b6692e9817627423f1bce6db26428`
and the pre-existing unrelated dirty vendor path
`third_party/scummvm/dists/win32/ScummVM.iss`. The installed partition table
matched the build; the verified app-only write erased `0x10000–0x44ffff`,
below LittleFS at `0xb10000`. The boot mounted SD read-only and LittleFS and
passed the `kyra.dat` checksum. An existing party was loaded, and the empty
save-name field was cancelled rather than saved; the original party was
reloaded afterward.

Logs and images under the ignored local `captures/touch-v1/` record the
behaviors in the status above. SBX assertions checked decision logs, repeat
timing and stop reasons, and selected pixel-region changes in 17
CRC-validated screenshots. A wall stopped forward after one failed repeat, a
corridor produced five repeats before a wall, back stopped after release,
and turns repeated at observed intervals of 400 and 410 ms.
Two incomplete screenshot transfers were rejected and recaptured; byte loss
is tracked in #28. The tested host press tool preceded the later host-only
deadline fix: its 250 ms log-read timeout could extend a requested hold; the
fix is covered by a host test, not a second device run.

Separately, 20-second title-menu captures on the pre-rebase images
`aef0eeafd3940770db92eb9e7312db67dafceecf` and
`c5616d13f66506f924810c013c1c8a09c85a823a` recorded four idle-task watchdog
reports before the sub-tick delay fix and none after. This is a bounded
comparison, not proof of sustained stability.

### Memorize and pray touch check (#34)

On 2026-11-28, Greg reported that physical taps worked in both the Memorize
and Pray menus on the combined #34/#35 candidate, source revision
`eb43b21128d3e84fa1aaba8d603019fb0ccfaad4`, app SHA-256
`a393a80ec4fc52a767236b5a8e5b3b51041af82212c623328e7502b9449f2236`.
The candidate includes the #34 branch commits and the separate #35 change;
this is not a test of a #34-only firmware image. The brief play check does
not verify other menus, physical touch latency or sustained panel stability.

### Save-overwrite Yes/No touch check (#52)

On 2026-11-28, Greg reported that the Yes/No prompt looked great on the
combined #52/#53 play-check candidate, local source revision
`7a55b71b999fcc0964d72def4cbbaf663045daad`, performance app SHA-256
`3b8d4f9e246bd5f5a66c5eddc7b2ad0bfbaff7164c14674b5d0f708cc58c873b`
(4,032,256 bytes), flashed app-only with a verified digest. The candidate
also contains the separate #53 save/load page-button change, so this is not a
test of a #52-only image. The report does not itemize individual tap
sequences or other prompts, and does not verify physical touch latency or
sustained panel stability.

Host evidence: `python -m unittest
tests.test_eob_confirm_dialogue -v` in SBX runs the real `confirmDialogue2`
with scripted taps and fails without the fix. To check on the device, flash a
performance build app-only (see above; this preserves LittleFS saves), load
or create a game, open the save menu and save over an existing slot. On a
fresh prompt each time, tap: Yes then No, No then Yes, No then No, Yes then
Yes. The **first** tap must register the tapped button, so the second tap
never lands on the prompt. With `--debugflags=Touch` the serial log shows
`eob-touch: confirm tap x=N y=M` for each click. Saving over a slot writes
LittleFS `/scummvm-data`; use a throwaway slot.

### Simple-menu stale touch highlight (#61)

**Status: Greg accepted the Waveshare play test; Sunton is unverified.**
Character creation (race/sex, class, alignment), the EOB1 title menu and the
EOB2 main and utility menus share `GUI_EoB::simpleMenu_process`. In touch
mode it now hit-tests the pointer only on a fresh press, so the coordinate left by the
previous screen's tap no longer highlights a row of the next menu; see
[touch-controls.md](touch-controls.md). The change is in shared engine code,
so it applies to both boards.

Host evidence: `python -m unittest tests.test_eob_simple_menu -v` in SBX runs
the real `simpleMenu_process` with scripted per-frame input. It reproduces the
stock highlight with touch mode off, and with touch mode on checks a parked
pointer, a contact held across the transition, fresh taps (including at the
parked position), taps off the rows and keyboard navigation. It fails without
the fix and does not cover drawing or the backend event path.

Device check (either board, about one minute; no saves are written): flash
app-only, start a new party, and in character creation tap a lower race/sex
row that overlaps a class row. After lifting, the class screen must show the
default focus (first row), not the row under the old tap. Repeat class to
alignment, once keeping the finger down until the next screen appears. Then
tap the row at the same spot: it must select on the first tap. With
`--debugflags=Touch` each press logs `eob-touch: menu tap item=N` (`-1` off
the rows); idle frames log nothing. Screenshots of character creation are
acceptable evidence; never capture Greg's own party. The camp menu's separate
hover scan was not changed and remains an audit candidate under #10.

Off-device evidence (2026-11-28, pinned SBX, debug profile): source
`2fdcfa7d219d585d5db3f42ba71a6b679abd6fbe` (clean vendor tree). Sunton merged
image SHA-256
`9e0a364b8000eaf65c501fc6b23b039e957c918dfe696b1a5cfd3185b66daba8`; Waveshare
ESP32-P4-WIFI6-Touch-LCD-5 merged image SHA-256
`5fb7bf94b56e8d4a7938b0354f3a11e5e9355b4fca34b2bace6aae69333ea6d8`. All 143
host tests passed. Neither image was flashed.

Waveshare flash (2026-11-28): after merging main (#68 autosave/resume, #70
automap), source `87eda317f66` (clean vendor tree, debug profile) passed all
180 host tests in SBX. esptool 5.6.0 identified an ESP32-P4 v3.2; the installed
partition table matched the build byte for byte at 115200, and only the app
(4,366,736 bytes, SHA-256
`00244c60374485f5e3e802904f6aa02c451dfc119c3555da1de2684d6de6f13b`; merged
image `9b72cd2ad54c85fb56b828bbe1d2ad549329c17c438ffe6b3a3808878539d35b`) was
written at `0x10000` at 921600, erasing `0x10000`-`0x43afff`, with the hash
verified. The boot reported that source, mounted the SD read-only (EOB1
detected) and LittleFS, resumed `eob.999` and passed the `kyra.dat` checksum.
On the Waveshare, reach character creation with Camp → Quit Game → Yes, then
Start a New Party. The subsequent `ca06cce103f` commit records the flash
evidence only; the installed firmware is from `87eda317f66`.

Manual validation (2026-11-28): after the requested EOB1 character-creation
play check on that Waveshare image, Greg reported "looks good, validated and
ready for a PR". Individual steps were not separately reported. Sunton and
EOB2 menu paths remain unverified on hardware.

### Save/load slot page buttons check (#53)

**Status: play check passed (Greg, 2026-11-28).** In touch mode the save, load and transfer dialogs have ▲/▼ page buttons between the `NNN/989` counter and Cancel; see [touch-controls.md](touch-controls.md). Host coverage is `tests/test_eob_save_slots.py` and `tests/test_eob_touch.py` in SBX. Greg's check, about two minutes, on a flashed candidate:

1. Open Load and Save. Note how many slot rows are visible (the DOS code shows 6; Greg previously reported 5) and that both buttons look like the game's own buttons.
2. Tap ▼ a few times: the list moves one page per tap and the counter follows. Hold ▼: it repeats after a short delay and stops when you lift or slide off. Tap ▲ back to the top; at the top it does nothing.
3. After paging, tap a row: it must save to or load that slot (the counter shows its number). Tap Cancel: the dialog closes.

With `--debugflags=Touch`, each press logs `eob-touch: saveslot page …` lines (press, repeat, stop) with the list offset. If a button does not respond, check that touch mode is on and that the press landed below the last row and left of Cancel.

Off-device evidence (2026-11-28, pinned SBX): source `5d984cfb4b80ad8ab3cf76b8e7ab106e2be1fc93` (clean vendor tree) built with `BUILD_PROFILE=performance bash tools/build.sh`, `CONFIG_LCD_RGB_RESTART_IN_VSYNC` unset: app SHA-256 `7471a84f86fee53ea43a32fb55d7a0f9bf40d609d8ffecd3174b3997da79c9e8` (4,032,192 bytes), merged image SHA-256 `f605b19185a053cd6a221bf616bc1e725724e64abd811f6b7f3122f8c36cf7af` (15,794,176 bytes). All 109 host tests passed. Not flashed.

**Device evidence (2026-11-28).** Greg play-checked a local, unpushed combined integration of this feature (functional commits through `5d984cfb4b8`) and the #52 Yes/No fix: source `7a55b71b999fcc0964d72def4cbbaf663045daad`, app SHA-256 `3b8d4f9e246bd5f5a66c5eddc7b2ad0bfbaff7164c14674b5d0f708cc58c873b`. He reported that both "look great". Which steps above he exercised individually, and the visible row count, were not reported. No serial log was captured.

### Compass automap check (#70)

**Status: flashed and booted on the Waveshare; Greg confirmed touch Back and accepted the clearer disabled-button appearance on 2026-11-28. Floor switching remains unverified on hardware and will be checked later by Greg.** Built for the Waveshare ESP32-P4-WIFI6-Touch-LCD-5 only; host coverage is `tests/test_eob_touch.py` and `tests/test_eob_automap_touch.py` in SBX. Behaviour and limits are in [touch-controls.md](touch-controls.md). Flash the candidate app-only (preserves LittleFS saves). Remaining checks, about two minutes, EOB1 (and EOB2 if available), with a party in the dungeon:

1. Note the party's square and facing, and pick up an item so it is held. Tap the compass: the full-screen map opens on the current floor with a stone column on its left holding **Up**, **Down** and **Back**. Check they read as part of the map's stone frame and are easy to hit.
2. If more than one floor has been visited, tap Up/Down: the map changes floor; a button is drawn as a flat, darker slot with a carved stone arrow and label (no gold, no bevel) and does nothing when no visited floor lies that way. Press a button and slide off before lifting: nothing happens.
3. Tap **Back**: play resumes on the same square and facing, the held item is still held, and the party neither moved nor attacked.
4. Open the spellbook and tap the compass area: the spellbook handles the tap and no map opens. Drag from a movement arrow onto the compass and lift: no map. Tab/Esc on a keyboard (serial) still open and close the map.

With `--debugflags=Touch` the serial log shows `eob-touch: automap open level=N`, `automap up|down|back tap|cancel` and `automap close level=N block=N dir=N`. Any capture for the issue must use the SCREENSHOT PARTY save, not Greg's own party. If the compass does nothing, check that touch mode is on, that the `automap` option is not off, and that the spellbook is closed.

Off-device evidence (2026-11-28, pinned SBX): engine commit `20e483014f6`, tests `15f6041a309`, `BOARD=waveshare-esp32-p4-wifi6-touch-lcd-5` debug build: app 0x428020 bytes, 65% of the smallest app partition free; no new warnings in the changed files. The full host suite passed. The Sunton was not built.

Device evidence (2026-11-28, after merging `main` with #68 autosave): source `e84c04f5259`, debug build, 170 host tests passed in SBX. Host esptool 5.6.0 identified an ESP32-P4 v3.2; the installed partition table matched the build byte for byte (read at 115200; 921600 corrupted the read). The 4,366,528-byte app (SHA-256 `be893dd347758de5fe34230e1c1e009e2a471e1da9773c3d9a779b20266022b5`) was written app-only at 921600, erasing `0x10000`-`0x43afff` below LittleFS at `0xc10000`, and esptool verified its hash. The boot log reported that source, mounted the SD read-only and LittleFS (2,297,856 bytes used), passed the `kyra.dat` checksum and showed about 19.9 MB of free PSRAM before opening EOB1, with no panic or allocation failure. The compass tap, map buttons and Back were not exercised on the device.

Greg then found that touch Back inverted but did not close the map; Escape over serial closed it. Cause: `checkInput(nullptr, ...)` returns 0 for a left-button release, because `GUI_EoB::processButtonList` drops releases flagged `0x800` when it has no button list. The map loop therefore saw only presses. The fix (source `828592cdba3`) detects the lift from `EventManager::getButtonState()`; `tests/test_eob_automap_touch.py` now models the dropped release and fails without it. Device evidence (2026-11-28, source `c794ee00116`, all host tests passed in SBX): esptool 5.6.0 identified an ESP32-P4 v3.2, the partition table matched at 115200, and the app (SHA-256 `0772dab2dd55b01fad94d3f0200199e41f459ef80927855eec58a6d9a7060a2c`) was written app-only at 921600 with the hash verified. Boot reported that source and mounted LittleFS; the autosave resumed play. Injected `--button left` taps logged `automap open level=1` for the compass at (496,540), and `automap back tap` then `automap close level=1 block=656 dir=0` for Back at (91,629), with no further input. Up (91,91) and Down (91,222) logged nothing; on level 1 with no other visited floor both are dimmed, so floor browsing on the device is unverified. Greg has not yet re-checked by finger.

Greg confirmed Back by finger but did not notice that Up/Down were disabled: dimmed gold was too subtle. They are now drawn as flat, darker slots with carved stone markings (source `a4acbb63b02`); `tests/test_eob_automap_touch.py` checks the drawn states and fails with the old look. Device evidence (2026-11-28, source `94d05e071be`, 173 host tests passed in SBX): esptool 5.6.0 identified an ESP32-P4 v3.2, the partition table matched at 115200, and the app (SHA-256 `5ce89a8f87e3634b4b342dd9cc55b9735505d7febd8a795a2dd1c9fcf9a444b7`) was written app-only at 921600 with the hash verified. Boot reported that source, mounted LittleFS and resumed `eob.999`. Injected taps logged `automap open level=1`, nothing for Up at (91,91), and `automap back tap` then `automap close level=1 block=490 dir=0`. The new look was checked only in a host render of the real drawing code with a stand-in font, not a device capture; Greg has not yet seen it on the panel.

Final acceptance (2026-11-28): after the checks recorded above, Greg confirmed Back works by finger, accepted the updated appearance ("this looks good"), and requested a ready PR. This acceptance does not establish floor switching, held-item preservation by a manual test, EOB2 hardware behaviour, or the other remaining checks above; floor switching is explicitly deferred to a later play test.

**Legend overlap fix (#75, 2026-11-29).** Cause: `createLayout()` shifted the map right by the touch column but placed the side panel at `inX + mapW + gap`, omitting the column, so on the 1280x720 overlay the legend panel started at x 788 over a map ending at x 930, and the stone strip right of the panel stayed empty. The panel now starts after the map (x 940–1260); the cell size (19 px, height-limited) and the touch column are unchanged. Host coverage: `AutomapLayoutTests` in `tests/test_eob_automap_touch.py` compiles the real `createLayout()` for 1280x720 and 800x480, with and without touch, and checks the regions are disjoint and the 32x32 floor fits; it fails without the fix. Device evidence: source `d11724881f7`, debug build, 212 host tests passed in SBX; esptool 5.6.0 identified the ESP32-P4 v3.2 (MAC e8:f6:0a:e9:7e:ce), the partition table read at 115200 matched the build, and the 4,374,112-byte app (SHA-256 `781a39976b36f5cdc4eadd053cc8ceca4393741bdd4eaf19690317d0fba5a14e`) was written app-only at 921600 with the hash verified, keeping LittleFS. Before flashing, the installed `db10053d946` reproduced the overlap on Greg's autosave (Middle Sewers). After flashing, boot reported the new source, resumed `eob.999` and passed the `kyra.dat` checksum; injected taps opened the map (`automap open level=2`), and CRC-validated captures showed the right-edge corridors near x 780–835 fully visible with the legend clear of the parchment. Up logged `automap up tap` and showed Upper Sewers with Up carved/disabled; Back logged `automap back tap` and a capture showed play resumed. These captures come from Greg's save, are local only and are not published; a SCREENSHOT PARTY capture remains open. The Sunton was not built or flashed.

Greg's visual sign-off (2026-11-29): "map looks great"; Back by finger was not separately reported.

### Swipe pad check (#33)

**Status: Greg reports "swipe pad feels good" on the corrected Waveshare candidate; the detailed queued-input checks were not individually reported.** Swipe pad remains a non-default option: an unset preference stays Arrows. Greg's earlier tryout of `bb131b4a0dc` (2026-11-29) was "swipe pad works good, just not sure its better than the buttons"; that earlier feel check applies only to that image.

**First candidate:** `bb131b4a0dc`, app SHA-256 `1cf5b80bc5a2092d0f98574f6352081d2030f96c649246aaaa6d2a5ab20ef85b` (4,374,000 bytes), was flashed app-only after its partition table matched. It booted, mounted LittleFS, resumed `eob.999`, passed the `kyra.dat` checksum and logged the pad box. It predates the nested-loop drop: a flick during a step or a "more" prompt could run once afterwards.

**Corrected candidate (2026-11-29):** `db10053d946`, app SHA-256 `20f5d0c1e4cd7446e8b54a54f9434e0f653b9a2280b47b1015d4975fec658081` (4,374,304 bytes). On the ESP32-P4 v3.2, the installed partition table read at 115200 matched the build byte for byte. The app-only write at 921600 erased `0x10000`–`0x43bfff`, below LittleFS at `0xc10000`; esptool verified the write and a separate `verify-flash` at 115200 matched the digest. The write did not touch LittleFS or the microSD. Boot logged the corrected revision, mounted LittleFS, resumed `eob.999`, passed the `kyra.dat` checksum and logged `eob-touch: pad box x=5 y=128 w=59 h=34`; serial was released. Greg subsequently reported "swipe pad feels good" on this image, without individually reporting the rapid-swipe or "more" prompt checks; those remain unconfirmed. EOB2 and the Sunton remain unverified on hardware. Local evidence is in `captures/33-corrected-flash-20261129-0125/`.

Behaviour, thresholds and limits are in [touch-controls.md](touch-controls.md) ("Swipe pad movement option"); the design record is D-020 in [decisions.md](decisions.md). Host coverage: `python -m unittest tests.test_eob_move_pad -v` in SBX (classifier, layout and rendering on a synthetic panel, and the real pad functions in a scripted stub main loop; it does not run the real button list, menus, drawing or backend gesture path).

**Dialogue play check (#84, not yet verified on hardware):** Set **Camp > Preferences > Movement** to **Swipe pad**. In the EOB2 forest encounter or at “Enter Castle Darkmoon”, tap the left-most choice once. It should select that option without a pad flash or movement. Back in the dungeon, swipe once to confirm one movement command. EOB1 NPC choices use the same loop. The host regression exercises `runDialogue` with the arrow list still active and checks both two- and three-choice layouts and the first swipe after the dialogue; it does not load either game's data. Waveshare debug firmware built at `76961b9784a` in the pinned SBX; no USB board was attached, so this fix has not been flashed.

- **Inputs:** Tap **Camp > Preferences > Movement** to switch from **Arrows** to **Swipe pad**. The change applies when the camp menu closes. Then use one-finger strokes starting on the pad (game x 0–67, y 121–175; Waveshare logical x 64–305, y 436–633; panel = (64 + 3.6·gx, 3.6·gy)). Tunables: `eob_touch_swipe_distance` 20, `eob_touch_swipe_max_ms` 1000, `eob_touch_pad_flash_ms` 250.
- **Outputs:** at most one stock arrow command per stroke with a brief pressed flash of its glyph, the saved `eob_touch_move_pad` setting, and `eob-touch: movement …`, `pad …` lines with `--debugflags=Touch`.
- **Safety gates:** touch mode on, low-res EOB (not SegaCD, hi-res or hi-colour), arrow art recognised at play-field load, arrow buttons in the active list, no touch keyboard; no command during a place swap. Toggling writes only the ScummVM config; moving the party changes game state in memory only.
- **Limits:** EOB2 layout and the Sunton are unverified; the corrected candidate's rapid-swipe and "more" prompt checks have not been individually reported. Serial `drag` sends down, one move and up back to back, so it exercises the engine decision, not the GT911 recogniser or stroke feel.

Optional serial check (Waveshare, Swipe pad selected, party in the dungeon, from the `SCREENSHOT PARTY` save if any capture is taken):

```sh
python -m tools.host_device drag --port "$PORT" --log-output captures/pad-up.raw   186 540 186 450
python -m tools.host_device drag --port "$PORT" --log-output captures/pad-left.raw 250 522 100 522
sbx exec -w "$PWD" "$SBX" bash -lc \
  'grep -aq "pad up -> forward" captures/pad-up.raw &&
   grep -aq "pad left -> turn-left" captures/pad-left.raw'
```

Detailed play checks (about two minutes, by finger): set **Camp > Preferences > Movement** to **Swipe pad** and close the camp menu; the arrows become one panel showing forward, back and the two turn glyphs. Swipe up, down, left and right on it, including once into a wall: each moves or turns once with a short pressed flash of that glyph. Tap the pad and make a diagonal stroke: nothing, no flash. Swipe rapidly during movement, then stop: there must be no extra steps afterward; busy strokes may be dropped, and a fresh swipe when idle should still work. While a "more" text prompt is waiting, swipe the pad, then dismiss the prompt by tapping elsewhere: nothing moves afterward. Tap a door and a floor item in the view: they react on touch-down. Open and close the spellbook and the compass map: the pad redraws cleanly. Switch back to **Arrows**: six arrows, strafe and hold-repeat return. Optionally reboot in **Swipe pad** mode to check it is remembered.

Troubleshooting: `pad unavailable` means the arrow art was not recognised and the arrows stay; `pad tap|ambiguous|timeout … -> none` means the stroke was too short, too diagonal or too slow; `-> none (busy)` means a command was still waiting; `(nested)` means a stroke or pending command was dropped at a nested poll or after a movement callback; `(swap)` or `(modal)` means it was gated; no `pad` line means the stroke started outside the pad, Arrows is selected, or another button list was active.

### Desktop SBX harness

**Pending.** Spec §7.1 asks for an SDL ScummVM build of `third_party/scummvm` in SBX. The pinned sandbox lacks `pkg-config` and `xvfb-run`; installing additional sandbox packages requires approval. EOB data is known only on Greg's read-only microSD, and the harness also needs a game-data location Greg approves. Never copy game data into the repository, firmware, CI or published artifacts. Until then, `tests/test_eob_touch.py` covers the pure decision helpers in SBX. It compiles `engines/kyra/engine/eob_touch.h` through a C++ shim. `tests/test_eob_memorize_menu.py` extracts the memorize/pray menu loop from `engines/kyra/gui/gui_eob.cpp` and runs it against a stub engine with scripted per-frame input and pointer positions; `tests/test_eob_confirm_dialogue.py` does the same for the `confirmDialogue2` Yes/No prompt, `tests/test_eob_simple_menu.py` for `simpleMenu_process`, `tests/test_eob_save_slots.py` for the save/load slot dialog's page buttons, `tests/test_eob_automap_touch.py` for the automap screen's touch buttons, and `tests/test_eob_move_pad.py` for the swipe pad. These do not cover drawing or the backend event path.

### Troubleshooting

- **No `eob-touch:` lines:** the firmware may predate `--debugflags=Touch`, touch mode may be off (`eob_touch_controls`), or the press missed a target. Check the `input source=injected` consumer line first.
- **Arrow repeat stops after one step:** the step was blocked, the finger left the arrow area, or a modal list replaced the play-field buttons. The `stop` reason says which.
- **A pointer is visible in touch mode:** an FM Towns or SegaCD cursor path, which is not covered, or touch mode is off.

## Display present contract and damage-aware redraw (#39, #38)

Game and backend code never handle panel geometry. `EspGraphicsManager::updateScreen()` describes what to show as a `scanout_source_t` (`main/scanout_fill.h`): the game surface (CLUT8 with a 256-entry RGB565 palette, or RGB565) or, while the GUI is up, the RGB565 overlay; plus the optional CLUT8 software cursor (pixels, top-left position, size, key color and RGB565 palette, all in source coordinates). It passes the `display_rect_t` damage rectangles changed since its last successful present to `board_display_present()` (`main/board_display.h`). On failure it keeps the damage and reports it again.

The board layer implements `board_display.h`:

- `board_display_size()` gives the physical panel size; the GUI overlay is created at this size.
- `board_display_placement()` chooses where a source of a given size goes. The backend keeps it only to map touch points (`panel_map_point`). The Sunton board uses `panel_fit_rect` (aspect-preserving, centred letterbox); another board, such as an ESP32-P4 panel, can choose differently without backend changes.
- `board_display_present()` owns buffering and push. The Sunton board takes its inactive PSRAM framebuffer, calls `display_present_compose()` (`main/display_present.{h,c}`) and swaps with the existing frame-sync handshake. Any failed or uncertain swap, and the `sunton_input_visualize` debug overlay, call `display_present_invalidate()`. The low-level render/present calls are private to `board_sunton.c`.

`display_present` and `scanout_fill` are pure, board-agnostic C compiled both in firmware and in host tests. `scanout_prepare()` builds panel-row/column lookup tables that reproduce the earlier forward nearest-neighbour blit, including letterbox bands and overlap order, for any panel up to 1280x1280. `scanout_fill()` converts each distinct source row once, copies repeated output rows and draws the cursor with the same forward mapping. `scanout_fill_rect()` does the same for a clipped panel rectangle, preserving all other pixels. The scaler is ported from the unmerged no-framebuffer prototype (`gregose-sunton-nofb-prototype`, `19ab94d25d6`); its ISR bounce-buffer scanout, which failed on the device, is **not** used. The board allocates the composer state (tables, bounded damage sets and two palette snapshots) in PSRAM so internal heap is unaffected.

`display_present_compose()` tracks two stable buffer IDs, each with validity, destination pointer and up to eight stale panel rectangles. Every reported source change is mapped using the forward scaler's clipped bounds and accumulated for **both** buffers, including an inactive buffer skipped for multiple frames. Intersecting rectangles merge; exceeding the bound collapses the set to its enclosing rectangle. Only the selected buffer's pending damage is rendered and cleared. Initial/replaced buffers, changes to source identity/format/pitch/geometry/placement, and explicit invalidation rebuild the full panel once per buffer. This clears letterbox bands when necessary; subsequent content or palette changes leave valid bands alone.

The composer compares all 256 RGB565 palette entries, not palette pointer identity. Cursor position, visibility, dimensions, key color, pointer and palette changes damage the old and new cursor extents, not the entire game. Callers must report in-place cursor bitmap changes as source damage. The backend retains separate game and generic GUI overlay dirty bounds plus cursor-change/transition state; it reports old/new cursor damage on shape edits, and skips presentation entirely when nothing changed. Overlay clear/show/hide and game reinitialization are handled explicitly. EOB's native touch keyboard draws on the **game surface**, not the generic GUI overlay. A failed present retains backend damage; the board invalidates composition history after failed/uncertain swaps before either buffer is reused. No driver, compiler, debug or panel settings change.

**Counters.** Every 10 s while frames are presented, the Sunton board logs one line, for example:

```
sunton-display: present window_ms=10012 frames=300 full=300 compose_avg_us=... compose_max_us=... present_avg_us=... present_max_us=... px_per_frame=384000 rows_per_frame=480 conv_rows_per_frame=200 damage_px_per_frame=...
```

`compose_*` is CPU time spent writing the framebuffer; `present_*` adds the push and frame-complete wait. `px_per_frame`, `rows_per_frame` and `conv_rows_per_frame` are panel pixels and row spans written and source row spans converted (separate rectangles on the same row count separately); `damage_px_per_frame` is the source area the backend reported, including overlapping rectangles. These are plain counters with two `esp_timer_get_time()` calls per present; they do no heap walks or allocation. The existing `presented=... frame_callbacks=... timeouts=...` line is unchanged. No device numbers have been recorded for #38.

**Host check.** `tests/test_scanout_fill.py` compiles the production `scanout_fill.c`, `display_present.c` and `panel_map.c` with the previous full forward blit/cursor oracle (equivalent black-band clearing is simplified to a full clear for arbitrary clipped placements). Starting both from different stale buffers, it compares every pixel for EOB 320x200 CLUT8, 640x400, downscaled, odd-scaled and padded-pitch sources; RGB565 sources; the overlay with and without cursor; cursors larger than 32x32, clipped at every edge, with out-of-range key color and with cursor or game palette; and 1024x600 and 720x1280 panels. Deterministic multi-frame sequences additionally cover alternating and repeatedly selected buffers, accumulated inactive damage, rectangle-set overflow, negative/off-source rectangles, partial source edits under a cursor, cursor movement/hide/show/shape/hotspot/key/palette changes, same-pointer palette edits, overlay edits/clear/transitions, geometry/source reinitialization, replacement buffers and explicit uncertain-swap invalidation. It also checks blank presents and rejected sources. Run it in SBX:

```sh
sbx exec -w "$PWD" "$SBX" bash -lc \
  'source "$IDF_PATH/export.sh" >/dev/null 2>&1 && python -m unittest tests.test_scanout_fill -v'
```

Evidence (2026-11-27, pinned SBX): revision `45e049731c08daf7d4e735149ebe7ff8f506026a` built with `tools/build.sh` (merged image SHA-256 `f69cf7e27aef613f268abd0f409ba83123797e9f702968bb5a38d45f05c5e23d`, clean vendor tree) and all 78 host tests passed. It was not flashed. This proves pixel equivalence of composition, not on-device timing, PSRAM contention or physical panel stability. Greg's short play session is the human check for this change.

Matched #38 host work counts (2026-11-27, pinned SBX; same 800x480 panel, EOB 320x200 CLUT8 source, warmed buffers, pixel-for-pixel full-render oracle):

| Change | Full-render pixels / rows / converted rows | Damage-aware pixels / row spans / converted spans |
| --- | --- | --- |
| Unchanged | 384000 / 480 / 200 | 0 / 0 / 0 |
| 10x5 source rectangle at (40,50) | 384000 / 480 / 200 | 288 / 12 / 5 |
| 16x16 cursor from (100,50) to (200,120) | 384000 / 480 / 200 | 2888 / 76 / 32 |
| Full game damage, valid letterbox bands | 384000 / 480 / 200 | 368640 / 480 / 200 |

The partial update writes 99.925% fewer pixels and 97.5% fewer row spans; full game damage saves only the 15360 letterbox pixels (4%). These are work-reduction measurements, **not a speedup, flicker fix, firmware/hardware acceptance or physical stability claim**. Initial/invalidation frames still write 384000 pixels. Unchanged backend updates skip the board call; an unchanged direct composer call writes zero pixels. This task is off-device only: no flashing, reset, soak, scripted play or hardware replay. Later acceptance is Greg's ordinary short play test, not an automated display experiment.

#38 validation (2026-11-27, pinned SBX): implementation revision `21636243eb5dd2676a844efc1b03b4aa0add5e55` passed the targeted oracle, all 78 host tests and an address/undefined-behavior sanitizer run of the same C harness. `tools/build.sh` produced merged image SHA-256 `c1d03f06a25caf306883c7a45b36416befaea5489d1e360e16f21d6f472825f8`, 15794176 bytes, with app size `0x442760` (61% of the smallest app partition free). The manifest records the untouched, pre-existing encoding edit in `third_party/scummvm/dists/win32/ScummVM.iss` as a dirty vendor input; it is not in the #38 commits. No game data was included and no hardware was accessed. This is not a clean-vendor firmware acceptance result.

**Troubleshooting.** A `screen presentation failed: ESP_ERR_INVALID_ARG` from `EspGraphicsManager` means invalid source/pitch/palette/cursor palette, damage pointer/count or buffer ID, or a panel above 1280x1280; the buffer is left untouched. Damage-less in-place surface/shape edits cannot be detected: report those rectangles explicitly. If an external writer touches a framebuffer, invalidate both records before composing again. A missing `present window_ms=` line can mean no frame was presented successfully, including an intentionally unchanged screen.

## EOB particle-effect pacing (#35)

**Symptom.** A Magic Missile that hits a target stalled combat for a minute or more; one that hit nothing did not. Only a hit runs `EoBCoreEngine::explodeObject()` → `Screen_EoB::drawExplosion()` (`magicObjectHit()` explodes only when the spell connected), so the impact explosion is the only code that differs.

**Cause.** The explosion animates 35 particles over about 3,500 steps and paces them against a 500 ms schedule, calling `updateScreen()` when a 60 Hz frame is due. Each particle pixel adds a dirty rectangle, so every update is a full-screen present: the board composes the full 800x480 frame and waits for the next panel refresh (13 MHz pixel clock, 816x496 total = 31.1 ms). Upstream pushes the schedule forward by a slow update's overrun but leaves the next frame due immediately. Once a present lasts longer than the backend's 30 Hz limit (compose above about 31 ms, so it spans two refreshes), each particle step presents. The model reproduces about 3,445 presents and 215 s for one explosion. `drawVortex` (Cone of Cold) has the same loop.

**Fix.** `engines/kyra/graphics/eob_anim_pacing.h` makes the next frame due one frame after a slow update ends; fast updates keep the upstream schedule. The explosion still shows every particle step, with the same colors, motion, sound and damage; only the present rate under slow presents changes. See the downstream record.

**Host check.** `tests/test_eob_anim_pacing.py` extracts the production `Screen_EoB::drawExplosion` and `drawVortex` verbatim from `screen_eob.cpp` and compiles them with the vendored header against a minimal `Screen_EoB` stand-in (two 320x200 pages, deterministic RNG, synthetic color tables and `_gfxMaxY`, since the real tables live in `kyra.dat`). The upstream oracle is the same source with the four helper call sites rewritten to the v2026.4.0 lines. The modelled clock has the 30 Hz backend limit, compose time plus wait for the 31.1 ms refresh, and 10 ms FreeRTOS ticks (`CONFIG_FREERTOS_HZ=100`). The test checks that all four pacing sites use the helper; that the upstream impact explosion stalls (over 60 s; 214-557 s across the four `explodeObject` distances) at 35 ms compose but not at 28 ms; that the fixed explosions finish in under 3 s (0.8-2.6 s) at 2-90 ms compose, and the vortex within its fast-present time plus compose and two refreshes per present, without extra presents; that slow presents leave the drawn pixels and final page identical to upstream; that fast presents give identical timing, presents and presented frames; and the helper's overrun and backwards-clock rules. A miss never calls `explodeObject`, so it never enters these loops; that path is unchanged by construction and is not exercised by the test:

```sh
sbx exec -w "$PWD" "$SBX" bash -lc \
  'source "$IDF_PATH/export.sh" >/dev/null 2>&1 && python -m unittest tests.test_eob_anim_pacing -v'
```

Evidence (2026-11-28, pinned SBX): revision `f3ba41d299644ef99e03f15088185dc52dc8c778` built with `BUILD_PROFILE=performance bash tools/build.sh` (clean vendor tree, merged image SHA-256 `62323843fe596409f8ba52f5511c53086ac1b433d6fdc6a153255f8b8e839796`, 15794176 bytes) and all 89 host tests passed. After the host check was revised to compile the production loops (test and docs only; firmware sources unchanged), all 91 host tests passed in the same SBX. That image was not flashed; the combined play-check image below was.

**Device evidence (2026-11-28).** A local, unpushed play-check integration of this fix and #34 (source `eb43b21128d3e84fa1aaba8d603019fb0ccfaad4`, performance profile, `CONFIG_LCD_RGB_RESTART_IN_VSYNC` unset) was flashed app-only: app SHA-256 `a393a80ec4fc52a767236b5a8e5b3b51041af82212c623328e7502b9449f2236`, 4,030,544 bytes. The installed partition table matched the build byte for byte; at 115200 baud the write erased `0x10000`-`0x3e8fff`, below LittleFS at `0xb10000`, and `esptool verify_flash` matched the digest (460800 baud corrupted a read on this CH340 link). The boot reported that source revision, mounted SD read-only and LittleFS, and passed the `kyra.dat` checksum. Its startup present window logged `compose_avg_us=37535 compose_max_us=62440` with mostly full frames, and `updateScreen took` 65-92 ms: full-frame compose on this device is above the about 31 ms the model needs for the upstream stall. That measures menu screens, not an explosion. **Play check passed (Greg, 2026-11-28):** on this image, a Magic Missile hit's explosion played promptly and combat continued; Greg reported that both #34 and #35 "look good". No serial log was captured during the play check, so the explosion's present count and duration were not measured; Cone of Cold was not separately reported. The pre-fix stall was not re-measured on the device.

**Play check (human).** Flash the image, cast Magic Missile at a monster until it hits, and cast one at an empty corridor. Expected: the impact explosion plays in about a second, combat resumes, and damage messages are unchanged; a miss is unchanged. Optionally cast Cone of Cold. With the serial log attached, `updateScreen took ... us` warnings during an explosion indicate slow presents; on the old image a hit should log thousands of them, on this one about a dozen.

## Busy-poll idle yield (#81)

**Symptom (Greg, 2026-11-29, Waveshare, EOB2).** A full-screen teal flash, covering the letterbox bars as well as the game, recurred at irregular 5-30 s intervals while an NPC conversation or a choice menu such as "Enter Castle Darkmoon" stayed open. Greg's earlier short EOB2 sample (boot, SD-save import, load and play) is recorded in [boot-ux.md](boot-ux.md#unverified).

**Cause.** `KyraRpgEngine::processDialogue()` (upstream, reached through `EoBCoreEngine::runDialogue()` for NPC dialogue and choice menus) loops on `checkInput()` and `updateScreen()` without sleeping. The backend's `updateScreen()` returns early under its 30 Hz limit and `pollEvent()` never blocks, so the `scummvm` task held CPU1 and the task watchdog fired every 5 s (`task_wdt: ... IDLE1 (CPU 1)`); decoded backtraces sat in `OSDMessageQueue::pollEvent`, `OSystem_esp32::getMillis` and `xQueueSemaphoreTake`. A capture during the flash had about 35 s without presents and only these watchdog dumps. The bars are outside the game source, so the flash is a scanout disruption, not a game palette effect; the exact path from the watchdog dump to the panel was not isolated.

**Fix.** `main/idle_yield.c` records each real sleep in `OSystem_esp32::delayMillis()`; if `pollEvent()` runs 100 ms (`IDLE_YIELD_MAX_BUSY_US`) after the last sleep, it sleeps one tick first. Normal gameplay already sleeps between frames and never triggers it. Engine code, dialogue progression and palettes are unchanged.

**Host check.** `tests/test_idle_yield.py` compiles the policy and models a non-sleeping dialogue loop (forced yields, longest busy run bounded), a paced gameplay loop (no forced yields) and a slow-present loop:

```sh
sbx exec -w "$PWD" "$SBX" bash -lc \
  'source "$IDF_PATH/export.sh" >/dev/null 2>&1 && python -m unittest tests.test_idle_yield -v'
```

**Device evidence (2026-11-29).** Debug build of `b76fed1ea12` flashed app-only to the Waveshare (partition table matched; esptool verified the hash; saves kept). Greg loaded his EOB2 save, held an NPC conversation and the "Enter Castle Darkmoon" menu, and reported no flash, with conversation and gameplay normal. A later 2-minute serial capture after his reboot had no `task_wdt` lines but did not cover dialogue, so the absence of watchdog dumps during dialogue is not measured. No screenshots were taken because Greg's EOB2 saves are personal.

**Troubleshooting.** If a full-panel flash returns, capture serial and search for `task_wdt` / `IDLE1`; decode the PCs with the matching ELF to find the loop that is not sleeping. Sunton is untested with this change.

## Sunton audio findings (#8)

**Status (2026-11-28):** Greg parked Sunton audio; the crackling in #8 is not fixed. The experimental code is not part of main. Detailed evidence is preserved locally on branch `gregose-sunton-audio-output` at `9f79aaedb47` in `docs/build.md` under "Bounded retry ladder" and "MAX98357 44.1 kHz output experiment".

**Mixer timing:** The original mixer starved against an 11.6 ms block budget at 22.05 kHz while sharing core 0 with the RGB PSRAM bounce-buffer ISR; the cause of the stalls was not isolated. Variant v2 moved the mixer to core 1 at priority 6 and placed smaller MAME OPL tables in internal RAM. During music it measured zero underruns, drops and late blocks and `mix_max_us` at most 6,200 (6.2 ms), but Greg still heard consistent pops and crackles.

**Wire rate and remaining diagnosis:** The U4 marking and placement suggest a MAX98357A, but its identity and straps are unconfirmed. Its [datasheet](https://www.alldatasheet.com/html-pdf/623796/MAXIM/MAX98357A/2996/19/MAX98357A.html) excludes 22.05 kHz and 11.025 kHz LRCLK in standard I2S and supports 44.1 kHz. A v2-derived test duplicated each 22.05 kHz PCM frame for 44.1 kHz I2S, retaining the mixer, OPL tables, core, gain, pins and queued duration. About 110 seconds of music had zero short writes and underruns, although one short write occurred during silent startup; Greg heard the same crackles. Correcting measured starvation and the unsupported wire rate did not fix the sound. PCM/OPL generation, digital-link integrity, amplifier/straps/power and the speaker remain unisolated. If reopened, observing BCLK/LRCLK/DIN at the amplifier during a pop is a possible discriminator; use authorized access and proper probing, and never ground either differential speaker lead.

**Sunton wiring:** The provisionally accepted ESP3D v1.1 map uses GPIO0 BCLK, GPIO18 LRCLK and GPIO17 DIN; board continuity is unverified. GPIO0 is also the BOOT/auto-reset net: never press BOOT or toggle DTR/RTS while BCLK is driven. R17 is unpopulated, but GPIO18 isolation from the touch interrupt is inferred, not measured.

**P4 boundary:** The portable concept is ScummVM/OPL -> mixer -> interleaved signed 16-bit stereo PCM -> board-specific output. The Waveshare P4 implements it ([Waveshare P4 audio](#waveshare-p4-audio-63), #63) with the board-neutral mixer and PCM helpers from the parked branch. It carries over none of the Sunton core affinity, DMA sizing, OPL table placement, MAX98357 rate doubling, pins or gain.

**Rollback identification:** The accepted pre-audio app SHA-256 is `3b8d4f9e246bd5f5a66c5eddc7b2ad0bfbaff7164c14674b5d0f708cc58c873b`; the earlier #52 rollback app is `a393a80ec4fc52a767236b5a8e5b3b51041af82212c623328e7502b9449f2236`. These identify app-only images, not tracked firmware artifacts. After the final 44.1 kHz listen, the experimental candidate was left installed and rollback was not performed. Verify the installed app, partition table and image hash before any future authorized flash.

## Troubleshooting

- **`docker ps` fails:** this does not diagnose SBX. Check `sbx daemon status` and, if stopped, run `sbx daemon start`; then retry the documented `sbx` commands. If SBX itself fails, stop and report. Do not start or switch to Docker, Colima, or another runtime.
- **Sandbox or source identity:** verify the mount, blank forwarding variables, image digest and IDF version as above. The host revision is passed explicitly; a dirty worktree means that revision alone does not identify the sources, though the sidecar also records a tree hash.
- **Serial busy or no logs:** stop other monitor/client processes, confirm the verified port, and capture while resetting. Boot logs can precede a late monitor.
- **Screenshot timeout or decode failure:** confirm the endpoint booted and use the runtime baud matching that firmware (230400 for the issue #4 image; 115200 for older images unless otherwise identified). The decoder intentionally rejects incomplete, reordered, CRC-invalid, or malformed compressed data. Do not interpret a partial file or sidecar as a screenshot; recapture. For a lower-rate fallback, configure and rebuild the firmware at 115200 as well as using host `--baud 115200`; a host-only change will not match the issue #4 image.
- **Touch missing:** verify the controller ID and both candidate I²C addresses. This board's R17 is unpopulated; do not assume GPIO18 controls INT or enable audio before the touch reset/address behavior is understood.
- **SD mount failure:** preserve the card and report the error; never retry with formatting or a writable mount. An early crash resulted from an uninitialized FatFS object; zero-initialize it before mount.
- **`KYRA.DAT` missing/corrupted:** the engine-data LittleFS image contains only ScummVM's `kyra.dat`; an earlier build logged `esp_littlefs: failed to read ... err=257` (`ESP_ERR_NO_MEM`) and internal-memory allocation failures. After a USB power cycle the PSRAM-first candidate mounted SD, detected EOB1 and reported `kyra.dat checksum PASS` without allocation failures. Repeating the diagnostic checksum on every archive-member open caused multi-minute startup and idle-task watchdog warnings. The verified game-start candidate checks only the first open and yields during long reads; it still logged one nonfatal idle-task watchdog warning during rapid small archive-member opens. Do not alter or copy Greg's game files.
- **Memory diagnostics:** after board initialization and before the ScummVM task, `heap_caps_malloc_extmem_enable(0)` makes normal allocations try PSRAM first. FreeRTOS task stacks and objects still use internal RAM; the shared 4 KiB read buffer and its mutex use static internal storage. Check startup/lifecycle `memory:` logs or request a one-shot `requested` checkpoint using the [on-demand workflow](#on-demand-memory-diagnostics-41); periodic `runtime` heap walks are disabled. `kyra.dat checksum PASS` is the app-side footer/MD5 check, not by itself proof that the engine loaded the archive. `ALLOC_FAIL` logs the first eight failed allocations with capability bits and up to six backtrace frames; `allocation_failures` retains the total. The diagnostic checksum reads only ScummVM engine data and adds startup I/O.
- **SD initialization after reset:** the PSRAM-first candidate (image SHA-256 `d7d0235d5769d76a247e698c5a0daee3add02cecc2d57e0315838e66a91f1da1`) failed read-only SD initialization on three reset attempts (`ESP_ERR_INVALID_SIZE`, `ESP_ERR_NOT_SUPPORTED`, `ESP_ERR_INVALID_ARG`); a USB power cycle restored mounting. Leave the SD card untouched, and capture a new bounded boot. Never format or write the SD card.
- **Display frame-sync timeout:** do not make a missed completion fatal or overwrite a buffer with uncertain ownership. The driver logs and skips the update, retains both buffers, and resumes only after a later frame-buffer-complete callback. The final boot had two recovered timeouts and no reboot; physical stability still needs a fresh check.
- **Physical stability:** successful IDF initialization or a framebuffer BMP is not a panel test. Record a human observation and its duration; a short smoke check does not prove long-term stability.

## Build baseline verification

Verified with the actual `espressif/idf:v6.1.1` environment: `idf.py --version` reported ESP-IDF v6.1.1, the bundled compiler reported Xtensa GCC 15.2.0, and IDF listed ESP32-S3 and ESP32-P4 targets. A clean minimal ESP32-S3 build succeeded. The maintained-target firmware build also succeeded; its app image was 0x29810 bytes and the merged image was 235,536 bytes. The exact image checksum and build identity are in the generated sidecar.

The read-only host follow-up found one matching USB serial port. Before flashing, a five-second capture returned 0 bytes from unidentified firmware. `esptool flash-id` reported ESP32-S3 revision v0.2 and 16 MB physical flash, then issued a hard reset; this identifies the silicon and flash capacity, not the board/module SKU. After explicit approval, the host tool wrote the merged image without a full-chip erase; esptool verified the written hash. A bounded post-write capture contained 1,974 bytes, its sidecar hash matched, and the startup log reported source revision `0dbe51933cc40cbff19334dadee2aa1a5f1fed6a`, ESP-IDF v6.1.1, and target `esp32s3`.

## Display and serial smoke evidence

The connected PCB is marked `ESP32-8048S050`; user photos show R17 unpopulated. Firmware revision `eb6c565f00807f9bb81dbdb1b130c1202d8fb7b3` reports 8 MiB octal PSRAM with the IDF memory test passing, initializes the RGB driver with internal bounce buffers, identifies GT911 at `0x5d` without driving GPIO18, and checks the `games/` directory using a disk adapter that refuses all writes. The card's contents remain user-owned.

The boot log reports 358,015 bytes free internal heap and 8,386,156 bytes free PSRAM before display setup, and 270,763 / 7,612,052 bytes respectively after display, touch, serial, and SD initialization. These are runtime snapshots, not ScummVM memory requirements. The first SD mount attempt crashed because its FatFS object was not initialized; the revision above fixes it and the subsequent bounded boot completed.

Two complete 800×480 RGB565 framebuffer captures on that revision decoded successfully in SBX. The first took 68.060 seconds at 115200 baud; the second device-side measurement was 68.040 seconds. Free internal heap was 279,575 bytes before and after the second transfer and free PSRAM was 7,612,052 bytes before and after. The framebuffer is locked during capture; physical input can queue, but a full queue is reported rather than silently accepted.

The second capture showed changes after acknowledged injected touch/drag, key, and text commands; a separate raw log records each kind reaching the device input consumer. The framebuffer comparison is not proof of physical panel stability. Greg observed stable vertical color bars (the bring-up pattern, since removed in #71) without flicker, shimmer, tearing or drift on revision `d2754e930d3de2e19fdd82e030dbe4a221d5743d`; this is a short human observation, not a long-duration stability test. During Greg's physical tap and drag test on that revision, the device log recorded GT911 down, move and up events in the input consumer, including near-edge coordinates. This is separate from the injected-input test.

The local, ignored evidence under `captures/` includes `m2-final-boot.raw`, `m2-physical-touch.raw` (previous revision), `m2-final-input-and-capture.raw`, and the decoded `m2-final-screen-1.png` and `m2-final-screen-2.png`. Host-tool `m2-host-tool-input.raw` separately demonstrates `--log-output`. The normal monitor and screenshot captures have sidecars with hashes; caller-supplied build identity must be checked against the boot log. These files are not game data and are not firmware inputs.

## EOB1 firmware evidence and remaining verification

On 2026-11-24, the subtree build at revision `a1796771548fe38585642d3d587425cf471f9188` was checked on the exclusively assigned Sunton. Its 4,425,776-byte app SHA-256 was `6e4109d7f74118598d227eca5c41d35369e3e84c52f584b5efe8f8280f3570c7`; the corresponding manifest's merged-image SHA-256 was `9fbcda259a9425833d994e99469dc0637dedd3f8c8ddb89c755e66dc80864d42`. **The merged image was not flashed.** The installed partition table matched the build byte-for-byte, and esptool verified the app-only write at 115200 baud. Its erase range was `0x10000`–`0x448fff`, below LittleFS at `0xb10000`. LittleFS mounted and existing save slots were visible; the original-save import was declined and an existing save was loaded without saving or overwriting a slot. The SD mounted read-only.

The 75-second boot log identified the revision, detected DOS/English EOB1 and reported `kyra.dat checksum PASS` with no allocation failures. One frame-sync timeout recovered. CRC-validated full-frame captures showed the loaded dungeon, then distinct views after injected turn and forward inputs; the consumer log recorded both taps. Two incomplete screenshot transfers were rejected and successfully recaptured. A read-only partition-table attempt at 460800 failed with serial corruption and succeeded at 115200; see [issue #28](https://github.com/gregose/esp-of-the-beholder/issues/28). These checks establish boot and bounded injected-input playability, not physical touch or panel stability, combat, or sustained gameplay. They precede the merge of #27; the combined firmware has not been checked on the device. The ignored local evidence is under `captures/issue26-subtree-a179677-20261124/`.

On image SHA-256 `a2c467b1bf8fd7f90e11f0f35b89ae42a1a2f65cf7fe3bdc3edd34237a8e8719`, built from revision `0aba749b4c5f10f99b463109e448670c9c5be97d`, the SD card mounted read-only, EOB1 was detected, `kyra.dat` passed the app-side checksum, and Greg saw the intro or title and reached character generation. A CRC-checked framebuffer showed character generation. He reported no flicker or horizontal shift during a brief physical check; longer physical stability is unverified.

The bounded software-reset boot reported no failed allocations or LittleFS errors. Internal free / largest / summed minimum in bytes were: backend ready `122891 / 40960 / 82400`; engine start `122891 / 40960 / 82400`; GUI overlay `122891 / 40960 / 82400`; PAK before and after open `122891 / 40960 / 82400`; KYRA before open `122891 / 40960 / 82400`; after open and checksum `122215 / 40960 / 82400`; runtime `122891 / 40960 / 82400`. The minimum exceeds 32 KiB but is not an exact simultaneous global minimum. The run logged one nonfatal idle-task watchdog warning during static-resource loading; a bounded runtime showed thousands of presentations with zero frame-sync timeouts. This software-reset log is distinct from Greg's later reported physical power-cycle and save/load check; neither is a sustained physical display test.

On image `6f650db4ee3784f7399d4e38d818580ad03b42d63de753cbc42ee0ee89cff510` from revision `83d37309608fb880f4ed655d2fc4ab9b8ecc7dbf`, a software-reset boot again mounted SD and passed the `kyra.dat` checksum without allocation failures or LittleFS errors. Internal free / largest / summed minimum in bytes were: backend ready, engine start, GUI, PAK before and after open, KYRA before open and runtime `122631 / 40960 / 81964`; KYRA after open and checksum `121955 / 40960 / 81964`. One startup frame-sync timeout recovered without a reboot; no idle-task watchdog warning occurred in the bounded boot. Injected touch and keys navigated character creation; a `GREG` text payload appeared correctly and Enter confirmed it in CRC-checked screenshots. After allowing the stats screen to render and explicitly tapping Keep, injected text and Enter completed a four-character party; tapping Play reached the dungeon in a CRC-checked screenshot. An incomplete screenshot transfer was rejected and successfully recaptured. A prior candidate's queued text rendered `GREG` as `GGGG`, motivating the reviewable Kyra patch. A separate preceding candidate (`efc1a6ec8e0b9a276b5f5ca60b1e61215082a0a8ac802049f13a137ba9e4ef74`) produced CRC-checked intro and title screenshots. Greg subsequently confirmed saving, hard power-cycling and loading on this image. This is a user-reported physical validation; the power-cycle boot was not captured in a log. The newer candidate has not received a physical-panel check; movement, combat and sustained gameplay remain unverified.

This is historical evidence for the pre-subtree patch-based build of ScummVM `7d2709da5136866589f7602f5f5a7b17de03420e`; it does not verify firmware built from the vendored subtree. The earlier final-night app binary is `0x430bb0` bytes; its 11 MiB app partition has `0x6cf450` bytes (62%) free. Bootloader size is `0x50b0` bytes, leaving `0x2f50` bytes in its partition gap.

The earlier final-night 30-second boot log recorded 271,423 bytes free internal heap and 8,386,156 bytes free PSRAM at startup; after ScummVM backend initialization it recorded 94,335 bytes and 6,029,480 bytes respectively. That earlier candidate selected EOB1 and opened an EOB data PAK, but Greg observed the `KYRA.DAT` missing/corrupted modal.

The earlier final-night build manifest reports `game_data_included: false`, its two per-file patch hashes, aggregate patch hash, image size, and image SHA-256. The merged image is 15,794,176 bytes (`0xf10000`); the generated LittleFS input directory contains only `kyra.dat`. Later manifests include all three patch hashes. No ScummVM sample game, user data, or SD content is copied into the repository or image.

The final-night image SHA-256 is `29419e930dded0f07056932d66d6b2c262085fdfdbdbf1bab0e8066907105c2a`; its manifest source-tree SHA-256 is `6c6f339dbb14819ec92704fce4c0e5995494f5271d3c73fb107a778324cac986` and `game_data_included` is false. These identify the flashed, pre-commit tree; the manifest's `source_revision` is the prior commit because the firmware changes were uncommitted at build time.

### Display flicker investigation

Greg reported periodic flicker and horizontal shifts on an early EOB1 build, source revision `e08b76e57b4414d3efdbd505b864f2222b7d32c5`; earlier color bars had appeared stable. That renderer updated the one PSRAM framebuffer while the RGB panel was scanning it. This makes tearing a plausible cause, but does not establish whether the panel also experienced DMA underruns. The observed `updateScreen` duration was about 109 ms, so the display update overlaps multiple refresh intervals.

The current fix uses two PSRAM framebuffers, draws only into the inactive one, and waits for the RGB driver's frame-buffer-complete callback before reusing the prior frame. A timed-out swap retains both buffers, skips that update, logs the timeout, and recovers ownership only after a later callback; the final 30-second log recorded two recovered timeouts and no reset. This does not prove physical stability. An earlier brief check on a prior candidate reported no tearing; Greg must recheck the final image and correlate any shift with SD scans, ScummVM rendering, serial/screenshot traffic, and flash activity. Inspect logs for `LCD underrun`.

The final-night flash used the dedicated Sunton at `/dev/cu.usbserial-1120` (USB VID:PID `1A86:7523`), after the read-only ESP32-S3 v0.2/16 MB flash-ID check. At 460800 baud, esptool wrote and verified the 15,794,176-byte image in 112.8 seconds (140.39 seconds total command time). A prior 921600-baud attempt was not reliable on this CH340C/Mac link; 460800 is the measured working rate. The monitor used 115200 baud, matching the firmware console. The successful final flash and boot capture are recorded in ignored `captures/m3-final-night.raw`; Greg later reported a physical power cycle and successful save restoration on this image, but the power-cycle boot was not captured. No sustained physical stability test was recorded.

```sh
ESPTOOL_BAUD=460800 python -m tools.host_device flash --port "$PORT" --confirm-layout-write
python -m tools.host_device monitor --port "$PORT" --baud 115200 --seconds 30 \
  --reset --output captures/m3-boot.raw --manifest dist/esp-of-the-beholder-sunton.json
```

In SBX, inspect startup, read-only SD scan, ScummVM detection/return, and heap/PSRAM logs; reproduce the static size and data-input checks with:

```sh
sbx exec -w "$PWD" "$SBX" bash -lc \
  'source "$IDF_PATH/export.sh" >/dev/null 2>&1 && idf.py size && find build/scummvm-data -maxdepth 1 -type f -print'
sbx exec -w "$PWD" "$SBX" bash -lc \
  'source "$IDF_PATH/export.sh" >/dev/null 2>&1 && grep -aE "backend ready|before ScummVM|scummvm_main returned|read-only SD|games entries|starting recursive|free internal=" captures/m3-boot.raw'
```

For the restart demonstration, capture another bounded log and reset the same board during capture:

```sh
python -m tools.host_device monitor --port "$PORT" --seconds 30 \
  --reset --output captures/m3-restart.raw --manifest dist/esp-of-the-beholder-sunton.json
```

If `/sdcard/games` is readable but EOB1 is not detected, stop before changing the mount or copying files; ask Greg for the exact DOS edition/language and inspect only the card in place. Do not format, write, or copy SD contents. A successful build, manifest, or directory listing is not evidence that the game intro appears.
