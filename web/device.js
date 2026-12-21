// SPDX-License-Identifier: GPL-3.0-or-later
import { ESPError, ESPLoader, SECURITY_INFO_FLAG_MAP, Transport } from "esptool-js";
import { inspectUpdate, requireCheck, sha, validatePayload, WRITE_BLOCK } from "./firmware.js";

function checkSecurity(info, secureDownloadMode, lastKey) {
  requireCheck(info?.chipId === 18, "P4 security response has no matching chip type. Reconnect USB.");
  const { flags, flashCryptCnt, keyPurposes, apiVersion } = info;
  const invalid = "Incomplete P4 security response. Reconnect USB.";
  requireCheck(lastKey === 5 && Number.isInteger(apiVersion) && apiVersion >= 0 && apiVersion <= 0xffffffff &&
    Number.isInteger(flags) && flags >= 0 && flags <= 0xffffffff &&
    Number.isInteger(flashCryptCnt) && flashCryptCnt >= 0 && flashCryptCnt <= 0xff &&
    typeof secureDownloadMode === "boolean" && Array.isArray(keyPurposes) && keyPurposes.length === 7, invalid);

  const reasons = [];
  if (secureDownloadMode || (flags & SECURITY_INFO_FLAG_MAP.SECURE_DOWNLOAD_ENABLE)) reasons.push("secure download mode");
  if (flags & SECURITY_INFO_FLAG_MAP.SECURE_BOOT_EN) reasons.push("secure boot");
  if (flags) reasons.push(`ROM flags 0x${flags.toString(16)}`);
  if (flashCryptCnt) reasons.push(`flash encryption counter ${flashCryptCnt}`);
  // Match esptool's get_security_info: validate all seven wire bytes, but
  // only indices through EFUSE_MAX_KEY correspond to key blocks on this chip.
  for (const [index, purpose] of keyPurposes.entries()) {
    requireCheck(Number.isInteger(purpose) && purpose >= 0 && purpose <= 0xff, invalid);
    if (index <= lastKey && purpose) reasons.push(`KEY${index} purpose ${purpose}`);
  }
  requireCheck(!reasons.length, `P4 security check blocked: ${reasons.join(", ")}. See USB help.`);
}

async function prepareRom(loader, previous) {
  const chip = loader.chip;
  requireCheck(chip?.CHIP_NAME === "ESP32-P4" && chip.IMAGE_CHIP_ID === 18 &&
    !loader.IS_STUB && !loader.syncStubDetected,
    "Wrong chip or not in ROM mode. Select the ESP32-P4 USB-to-UART port, never the C6.");
  checkSecurity(await loader.getSecurityInfo(), loader.secureDownloadMode, chip.EFUSE_MAX_KEY);
  const revision = await chip.getChipRevision(loader);
  requireCheck(Number.isInteger(revision) && revision >= 300 && revision <= 399,
    "This build needs ESP32-P4 revision 3.0 through 3.99.");
  requireCheck(await chip.usesUsbOtg(loader) === false && await chip.usesUsbJtagSerial(loader) === false,
    "Use the upper USB-C port (USB TO UART), not USB OTG.");
  const id = await chip.readMac(loader);
  requireCheck(/^([a-f0-9]{2}:){5}[a-f0-9]{2}$/i.test(id) && !/^(00:){5}00$|^(ff:){5}ff$/i.test(id),
    "Unable to identify this device.");
  requireCheck(!previous || (previous.id === id && previous.revision === revision),
    "Device changed during serial reconnect. Select the original handheld.");
  await chip.postConnect(loader);
  return { id, revision };
}

export class P4Loader extends ESPLoader {
  // Transport.read applies this to gaps in incoming data, not the whole read.
  FLASH_READ_TIMEOUT = 10000;

  // changeBaud() can reset into ROM and call connect(..., false) before
  // reloading the stub. Recheck the board and restore P4 flash power first.
  async connect(mode, attempts) {
    await super.connect(mode, attempts, true);
    this.board = await prepareRom(this, this.board);
  }

  async checkFlash(id) {
    requireCheck(this.IS_STUB === true, "P4 RAM stub is not running after the serial speed change.");
    requireCheck(this.FLASH_WRITE_SIZE === WRITE_BLOCK,
      "Expected a 16 KiB flash write block size. Use the upper USB TO UART port.");
    const speed = this.transport.baudrate;
    let current;
    try {
      current = await this.chip.readMac(this);
    } catch (cause) {
      throw new Error(`Could not recheck device identity at ${speed} baud. Reconnect USB.`, { cause });
    }
    requireCheck(current === id,
      "Device identity changed after loading the RAM stub. Reconnect the original handheld.");
    // Use esptool-js's detectFlashSize mapping but distinguish a silent bus
    // from an unknown density without displaying a device identifier.
    let flash;
    try {
      flash = await this.readFlashId();
    } catch (cause) {
      throw new Error(`SPI flash probe failed at ${speed} baud. Reconnect USB.`, { cause });
    }
    const response = flash === 0 ? "all zeros" : flash === 0xffffff ? "all ones" : "invalid";
    requireCheck(Number.isInteger(flash) && flash > 0 && flash < 0xffffff && flash !== 0xffff3f,
      `No valid SPI flash response (${response}) at ${speed} baud. See USB help.`);
    const density = flash >>> 16;
    const capacity = this.DETECTED_FLASH_SIZES[density];
    requireCheck(capacity, `Unknown flash capacity code 0x${density.toString(16)} at ${speed} baud. Expected 32 MB.`);
    requireCheck(capacity === "32MB", `Detected ${capacity} flash. This build requires 32 MB.`);
  }

  async identify() {
    await this.connect();
    await this.runStub();
    requireCheck(this.IS_STUB === true, "P4 RAM stub did not start. Reconnect USB.");
    await this.changeBaud();
    await this.checkFlash(this.board.id);
    // esptool-js does not send esptool's SPI_SET_PARAMS. The LittleFS region
    // crosses the 16 MiB boundary. Configure the stub in RAM.
    const params = new DataView(new ArrayBuffer(24));
    [0, 32 * 1024 * 1024, 65536, 4096, 256, 0xffff].forEach((value, i) => params.setUint32(i * 4, value, true));
    await this.checkCommand("configure 32 MB SPI flash", 0x0b, new Uint8Array(params.buffer));
    return this.board;
  }
}

export function makeReader(loader) {
  return async (address, length, progress) => {
    const data = new Uint8Array(length);
    progress?.(0, length);
    // Bound esptool-js's repeated packet concatenation. Each readFlash ACKs
    // 4 KiB packets but leaves the stub's final digest frame queued.
    for (let offset = 0; offset < length;) {
      const count = Math.min(128 * 1024, length - offset);
      let received = 0;
      let chunk;
      try {
        chunk = await loader.readFlash(address + offset, count, (packet, done) => {
          requireCheck(packet.length === Math.min(4096, count - received), "Incomplete flash packet. Reconnect USB.");
          received = done;
          if (done < count) progress?.(offset + done, length);
        });
      } catch (cause) {
        if (!(cause instanceof ESPError || cause instanceof DOMException)) throw cause;
        throw new Error(`USB read stopped after ${(offset + received).toLocaleString()} bytes. Check the cable.`, { cause });
      }
      requireCheck(chunk.length === count && received === count, "Incomplete flash read. Reconnect USB.");
      let trailer;
      try {
        trailer = await loader.transport.read(3000);
      } catch (cause) {
        throw new Error("Missing flash read trailer. Reconnect USB.", { cause });
      }
      requireCheck(trailer.length === 16, "Invalid flash read trailer. Reconnect USB.");
      data.set(chunk, offset);
      offset += count;
      progress?.(offset, length);
    }
    return data;
  };
}

export function bootStatus(log, revision) {
  const current = log.slice(log.lastIndexOf("beholder: source="));
  if (!current.startsWith(`beholder: source=${revision} idf=v6.1.1 target=esp32p4`)) return "unknown";
  return current.includes("beholder: display initialization: ESP_OK") &&
    current.includes("beholder: touch initialization: ESP_OK") &&
    current.includes("beholder: engine-data LittleFS mounted:") &&
    /beholder: game scan: [12]\/2 found/.test(current) && current.includes("boot-ui: eob2:")
    ? "ready" : "revision";
}

async function restart(transport, revision) {
  await transport.disconnect();
  await transport.connect(230400);
  await transport.setSignals(false, true);
  await new Promise(resolve => setTimeout(resolve, 100));
  await transport.setSignals(false, false);
  const reader = transport.device.readable.getReader();
  const timer = setTimeout(() => reader.cancel(), 15000);
  const decoder = new TextDecoder();
  let log = "";
  try {
    while (bootStatus(log, revision) !== "ready") {
      const { done, value } = await reader.read();
      if (done) break;
      log = (log + decoder.decode(value, { stream: true })).slice(-65536);
    }
    return bootStatus(log, revision);
  } finally {
    clearTimeout(timer);
    reader.releaseLock();
  }
}

export function makeDevice(port) {
  const transport = new Transport(port);
  const loader = new P4Loader({
    transport, baudrate: 921600, serialOptions: { bufferSize: 65536 },
    terminal: { clean() {}, write() {}, writeLine() {} },
  });
  return {
    get baudrate() { return transport.baudrate; },
    identify: () => loader.identify(),
    read: makeReader(loader),
    async write(id, address, data, progress, begin) {
      await loader.checkFlash(id);
      begin();
      await loader.writeFlash({
        fileArray: [{ address, data }], flashSize: "keep", flashFreq: "keep", flashMode: "keep",
        eraseAll: false, compress: true, reportProgress: (_, done, total) => progress(done, total),
      });
    },
    restart: revision => restart(transport, revision),
    async close() {
      if (port.readable || port.writable) await transport.disconnect();
    },
  };
}

// A session owns exactly one board, mode and pinned payload. Connecting never writes.
export async function prepare(device, build, mode, progress, retry, phase) {
  const { manifest, folder, get } = build;
  const { id, revision } = await device.identify();
  requireCheck(mode === "app" || (mode === "install" && !retry), "Invalid install mode.");
  const file = manifest.files[mode];
  requireCheck(!retry || (id === retry.id && retry.hash === file.sha256),
    "Reconnect the same handheld and keep the original build.");
  const installed = mode === "app" ? await inspectUpdate(device.read, manifest, retry, progress, phase) : null;
  if (installed?.current) return { revision, installed };
  phase?.("Checking the selected firmware…");
  const bytes = retry ? retry.bytes : await get(folder + file.path);
  await validatePayload(manifest, mode, bytes);
  let used = false;
  return {
    revision, installed,
    async flash(confirmed, erase, onWrite, onVerify) {
      requireCheck(!used && confirmed === true && erase === (mode === "install"),
        "Confirm the board and the intended operation first.");
      used = true;
      const receipt = mode === "app" ? { id, hash: file.sha256, boot: installed.boot, bytes } : null;
      await device.write(id, file.offset, bytes, progress, () => onWrite(receipt));
      onVerify();
      const result = await device.read(file.offset, file.size, progress);
      phase?.("Comparing the readback with the selected firmware…");
      requireCheck(await sha(result) === file.sha256, "Flash readback differs from the verified download.");
    },
  };
}
