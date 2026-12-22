// SPDX-License-Identifier: GPL-3.0-or-later
import { ESPLoader, SECURITY_INFO_FLAG_MAP, Transport } from "esptool-js";
import { flashDigest, requireCheck, TABLE, TABLE_MD5, TABLE_SIZE, validatePayload, WRITE_BLOCK } from "./firmware.js";
import { linkFailure } from "./serial_trace.js";

export const FAST_BAUD = 921600;
const ROM_BAUD = 115200;

class InstallerTransport extends Transport {
  // readLoop also calls trace() with browser error text when tracing is off.
  trace(message) {
    if (this.diagnostics && /^(?:un)?recoverable serial port error:/i.test(message)) this.diagnostics.rxErrors++;
  }
}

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

async function prepareRom(loader, expectedId) {
  const chip = loader.chip;
  requireCheck(chip?.CHIP_NAME === "ESP32-P4" && chip.IMAGE_CHIP_ID === 18 &&
    !loader.IS_STUB && !loader.syncStubDetected,
    "Wrong chip or not in ROM mode. Select the ESP32-P4 USB-to-UART port, never the C6.");
  checkSecurity(await loader.getSecurityInfo(), loader.secureDownloadMode, chip.EFUSE_MAX_KEY);
  loader.stage("P4 identity");
  const revision = await chip.getChipRevision(loader);
  requireCheck(Number.isInteger(revision) && revision >= 300 && revision <= 399,
    "This build needs ESP32-P4 revision 3.0 through 3.99.");
  requireCheck(await chip.usesUsbOtg(loader) === false && await chip.usesUsbJtagSerial(loader) === false,
    "Use the upper USB-C port (USB TO UART), not USB OTG.");
  const id = await chip.readMac(loader);
  requireCheck(/^([a-f0-9]{2}:){5}[a-f0-9]{2}$/i.test(id) && !/^(00:){5}00$|^(ff:){5}ff$/i.test(id),
    "Unable to identify this device.");
  requireCheck(!expectedId || id === expectedId, "Device identity changed. Reconnect the original handheld.");
  loader.boardId = id;
  loader.stage("Flash power");
  await chip.postConnect(loader);
  return { id, revision };
}

function flashIdError(id) {
  if (id === 0) return "all zeros";
  if (id === 0xffffff) return "all ones";
  if (id === 0xffff3f) return "no flash response";
  if ((id & 0xff) === 0 || (id & 0xff) === 0xff) return "invalid manufacturer";
  return null;
}

export class P4Loader extends ESPLoader {
  // A lost acknowledgment must not cause an automatic replay of a flash block.
  WRITE_BLOCK_ATTEMPTS = 1;
  ramBlocks = 0;

  stage(name) {
    this.step = name;
    this.transport.diagnostics?.stage(name);
  }

  async _connectAttempt(mode, reset) {
    const trace = this.transport.diagnostics;
    if (reset && trace) trace.resets++;
    this.stage("Reset");
    const result = await super._connectAttempt(mode, reset);
    // openAndSync discards these ROM observations when it runs out of resets.
    if (trace && /^Wrong boot mode detected/.test(result)) trace.boot = "wrong boot mode";
    if (trace && /^Download mode successfully detected/.test(result)) trace.boot = "download mode seen";
    return result;
  }

  async sync() {
    this.stage("ROM sync");
    const trace = this.transport.diagnostics;
    if (trace) {
      trace.syncs++;
      trace.replies = 0;
    }
    try {
      const response = await super.sync();
      this.stage("ROM security");
      return response;
    } catch (error) {
      // _connectAttempt consumes the specific cause before retrying SYNC.
      trace?.missedSync(error);
      throw error;
    }
  }

  // Don't let esptool-js retry a failed P4 security query as a 12-byte S2
  // response or reconnect to probe a legacy magic register at the same rate.
  async checkCommand(name, op, ...args) {
    if (op === this.ESP_MEM_BEGIN) this.stage("RAM begin");
    if (op === this.ESP_MEM_DATA) this.stage(`RAM data ${++this.ramBlocks}`);
    if (op !== this.ESP_GET_SECURITY_INFO) return super.checkCommand(name, op, ...args);
    if (this.securityFailure) throw this.securityFailure;
    try {
      return await super.checkCommand(name, op, ...args);
    } catch (cause) {
      this.securityFailure = new Error("Could not read P4 security information.", { cause });
      throw this.securityFailure;
    }
  }

  async memFinish(entry) {
    this.stage("MEM_END");
    await super.memFinish(entry);
    this.stage("OHAI");
  }

  async applyUsbFlashWriteSize() {
    this.stage("Stub interface");
    await super.applyUsbFlashWriteSize();
  }

  // esptool-js readReg() otherwise discards the stub's status bytes.
  async readPacket(op, timeout) {
    const packet = await super.readPacket(op, timeout);
    if (op === 0x08 && this.transport.diagnostics) this.transport.diagnostics.replies++;
    if (this.IS_STUB && op === this.ESP_READ_REG) {
      const status = packet[1];
      requireCheck(status.length === 2 && status[0] === 0, "Invalid RAM stub register response.");
    }
    if (this.IS_STUB && op === this.ESP_GET_SECURITY_INFO) {
      requireCheck(packet[1].length === 22 && packet[1][20] === 0 && packet[1][21] === 0,
        "Invalid RAM stub security response.");
    }
    return packet;
  }

  // Keep ROM and stub startup at 115200. The stock changeBaud() silently
  // reconnects after probing a legacy register that doesn't identify a P4.
  async switchStubBaud() {
    this.stage("Baud ACK");
    const rates = new DataView(new ArrayBuffer(8));
    rates.setUint32(0, this.baudrate, true);
    rates.setUint32(4, this.transport.baudrate, true);
    const [, status] = await this.command(this.ESP_CHANGE_BAUDRATE, new Uint8Array(rates.buffer));
    requireCheck(status.length === 2 && status[0] === 0 && status[1] === 0, "Invalid baud change response.");

    this.stage("Host baud");
    await new Promise(resolve => setTimeout(resolve, 50));
    const reopened = await this.transport.changeBaudrate(this.baudrate, this.serialOptions);
    await this.transport.drainInput();
    requireCheck(this.transport.baudrate === this.baudrate, "Serial port speed did not change.");
    // A Web Serial reopen can reset the board. Demand a fresh P4 stub
    // response before checking the original identity and touching SPI.
    this.stage(reopened ? "Stub security after reopen" : "Stub security in place");
    checkSecurity(await this.getSecurityInfo(false), this.secureDownloadMode, this.chip.EFUSE_MAX_KEY);
  }

  async probeFlash(id) {
    requireCheck(this.IS_STUB === true, "P4 RAM stub is not running. Reconnect USB.");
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
    let word;
    try {
      word = await this.readFlashId();
    } catch (cause) {
      throw new Error(`SPI flash probe failed at ${speed} baud. Reconnect USB.`, { cause });
    }
    requireCheck(Number.isInteger(word) && word >= -0x80000000 && word <= 0xffffffff,
      `Invalid SPI register value at ${speed} baud. See USB help.`);
    // readPacket() decodes a signed 32-bit SPI_W0. Only the three low bytes
    // were clocked in by RDID, as in the P4 IDF driver's three-byte copy.
    return { jedec: word & 0xffffff, raw: `0x${(word >>> 0).toString(16).padStart(8, "0")}`, upper: word >>> 24 };
  }

  async checkFlash(id, { recover = false } = {}) {
    const speed = this.transport.baudrate;
    let flash = await this.probeFlash(id);
    if (recover && flashIdError(flash.jedec)) {
      // The stub already greeted us. Don't replay ROM SYNC or P4 power-up.
      // Use default SPI pins and esptool 5.6's volatile NOR reset for warm re-entry.
      try {
        await this.transport.drainInput();
        await this.flashSpiAttach(0);
        await this.runSpiflashCommand(0x66, new Uint8Array(), 0);
        await this.runSpiflashCommand(0x99, new Uint8Array(), 0);
        await new Promise(resolve => setTimeout(resolve, 1));
      } catch (cause) {
        throw new Error(`Couldn’t reinitialize SPI flash at ${speed} baud (RDID ${flash.raw}). See USB help.`, { cause });
      }
      flash = await this.probeFlash(id);
    }
    const error = flashIdError(flash.jedec);
    const detail = `RDID ${flash.raw} at ${speed} baud.`;
    requireCheck(!error, `SPI probe failed (${error}). ${detail} See USB help.`);
    // Adesto encodes density in a different byte; its IDs cannot use this map.
    requireCheck((flash.jedec & 0xff) !== 0x1f, `Unsupported flash type. Cannot confirm 32 MB. ${detail}`);
    const density = flash.jedec >>> 16;
    const capacity = this.DETECTED_FLASH_SIZES[density];
    requireCheck(capacity, `Unknown flash capacity code 0x${density.toString(16)}. Expected 32 MB. ${detail}`);
    requireCheck(capacity === "32MB", `Detected ${capacity} flash. This build requires 32 MB. ${detail}`);
    if (flash.upper) {
      // Confirm all three bytes independently, not just the density code.
      const confirm = await this.probeFlash(id);
      requireCheck(confirm.jedec === flash.jedec,
        `SPI IDs disagree (RDID ${flash.raw} / ${confirm.raw}) at ${speed} baud. See USB help.`);
    }
  }

  async identify(attempts, expectedId, onSwitch) {
    this.stage("Port open");
    await this.connect("default_reset", attempts);
    const board = await prepareRom(this, expectedId);
    this.stage("Stub load");
    await this.runStub();
    requireCheck(this.IS_STUB === true, "P4 RAM stub is not running. Reconnect USB.");
    if (this.baudrate !== this.romBaudrate) {
      onSwitch?.();
      await this.switchStubBaud();
    }
    this.stage("Flash ID");
    await this.checkFlash(board.id, { recover: true });
    // esptool-js does not send esptool's SPI_SET_PARAMS. The LittleFS region
    // crosses the 16 MiB boundary. Configure the stub in RAM.
    const params = new DataView(new ArrayBuffer(24));
    [0, 32 * 1024 * 1024, 65536, 4096, 256, 0xffff].forEach((value, i) => params.setUint32(i * 4, value, true));
    this.stage("Flash setup");
    await this.checkCommand("configure 32 MB SPI flash", 0x0b, new Uint8Array(params.buffer));
    return board;
  }

  async digest(address, length) {
    this.step = address === TABLE ? "Partition table" : "Verification";
    requireCheck(this.IS_STUB === true, "P4 RAM stub unavailable for verification.");
    const label = address === TABLE ? "partition table checksum" : "on-board checksum";
    let result;
    try {
      result = await this.flashMd5sum(address, length);
    } catch (cause) {
      throw new Error(`Couldn’t get the ${label}. Check the USB connection.`, { cause });
    }
    requireCheck(typeof result === "string" && /^[0-9a-f]{32}$/.test(result), `Invalid ${label}.`);
    return result;
  }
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

export function makeDevice(port, trace) {
  const rates = [];
  let transport, loader;
  return {
    get baudrate() { return transport.baudrate; },
    get step() { return loader?.step ?? "Port open"; },
    get checkpoint() { return `${this.step} (${rates.join(" → ")} baud)`; },
    async identify(phase, expectedId) {
      // Reset into ROM on the same port with a fresh parser and security cache.
      // No partition check, write or verification is inside this retry loop.
      for (const baudrate of [FAST_BAUD, 460800, 230400, ROM_BAUD]) {
        rates.push(ROM_BAUD);
        phase?.(`Starting the RAM stub at ${ROM_BAUD} baud${baudrate === FAST_BAUD ? "" : " (fallback)"}…`);
        transport = new InstallerTransport(port);
        transport.diagnostics = trace;
        loader = new P4Loader({
          transport, baudrate, romBaudrate: ROM_BAUD, serialOptions: { bufferSize: 65536 },
          terminal: { clean() {}, write() {}, writeLine() {} },
        });
        trace?.begin(ROM_BAUD);
        let board, switching = false;
        try {
          board = await loader.identify(7, expectedId, () => {
            switching = true;
            rates.push(baudrate);
            if (trace) trace.rate = baudrate;
            phase?.(`Switching to ${baudrate} baud${baudrate === FAST_BAUD ? "" : " (fallback)"}…`);
          });
        } catch (cause) {
          const open = port.readable || port.writable;
          trace?.finish(open ? transport.baudrate : 0, cause);
          const unsupported = loader.step === "Host baud" && !open &&
            (cause.name === "NetworkError" || cause.name === "NotSupportedError");
          if (!switching || (!unsupported && !linkFailure(cause))) throw cause;
          expectedId ??= loader.boardId;
          loader.step = "USB close";
          if (open) await transport.disconnect();
          continue;
        }
        trace?.finish(transport.baudrate);
        loader.step = "Firmware check";
        return board;
      }
    },
    digest: (address, length) => loader.digest(address, length),
    async write(id, address, data, progress, begin) {
      loader.step = "Final board check";
      await loader.checkFlash(id);
      loader.step = "Write";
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
  const { id, revision } = await device.identify(phase, retry?.id);
  requireCheck(mode === "app" || (mode === "install" && !retry), "Invalid install mode.");
  const file = manifest.files[mode];
  requireCheck(!retry || (id === retry.id && retry.hash === file.sha256),
    "Reconnect the same handheld and keep the original build.");
  phase?.("Checking the selected firmware…");
  const bytes = retry ? retry.bytes : await get(folder + file.path);
  await validatePayload(manifest, mode, bytes);
  if (mode === "app") {
    phase?.("Checking the partition table on the board…");
    requireCheck(await device.digest(TABLE, TABLE_SIZE) === TABLE_MD5,
      "Partition table differs. Do not overwrite your saves.");
  }
  const expected = flashDigest(bytes);
  let used = false;
  return {
    revision,
    async flash(erase, onWrite, onVerify) {
      requireCheck(!used, "Reconnect the handheld before another write.");
      requireCheck(erase === (mode === "install"), "Erase confirmation does not match the installation type.");
      used = true;
      const receipt = mode === "app" ? { id, hash: file.sha256, bytes } : null;
      await device.write(id, file.offset, bytes, progress, () => onWrite(receipt));
      onVerify();
      requireCheck(await device.digest(file.offset, file.size) === expected,
        "On-board checksum differs from the verified firmware.");
    },
  };
}
