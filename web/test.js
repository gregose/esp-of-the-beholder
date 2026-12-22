// SPDX-License-Identifier: GPL-3.0-or-later
import test from "node:test";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFile, readdir } from "node:fs/promises";
import { buildLittlefsImage } from "@wasm-os/mklfs";
import wasmBytes from "@wasm-os/mklfs/assets/mklfs.wasm";
import { ESPLoader, getStubJsonByChipName } from "esptool-js";
import { APP, DATA, END, loadBuild, sha, validateManifest, validatePayload } from "./firmware.js";
import { loadInstallerZip } from "./installer_zip.js";
import { bootStatus, makeDevice, P4Loader, prepare } from "./device.js";
import { SerialTrace } from "./serial_trace.js";

const get = async path => new Uint8Array(await readFile(`../installer/${path}`));
const build = await loadBuild(get);
const { manifest, folder } = build;
const app = await get(folder + "app.bin");
const full = await get(folder + "install.bin");
const archive = await readFile("installer.zip");
const local = bytes => loadInstallerZip(new File([bytes], "installer.zip"));

function device() {
  const flash = full.slice();
  const writes = [], checksums = [];
  return {
    flash, writes, checksums,
    identify: async () => ({ id: "unit", revision: 302 }),
    digest(address, length) {
      checksums.push([address, length]);
      return createHash("md5").update(flash.subarray(address, address + length)).digest("hex");
    },
    async write(id, address, bytes, progress, begin) {
      assert.equal(id, "unit");
      begin();
      writes.push([address, bytes.length]);
      flash.set(bytes, address);
      progress(bytes.length, bytes.length);
    },
  };
}

const noop = () => {};

test("static site carries no build and the staged installer pins one revision", async () => {
  assert.equal(await loadBuild(path => readFile(`../guide/${path}`)), null);
  assert.deepEqual((await readdir("../guide")).sort(),
    ["dungeon.png", "eye.svg", "index.html", "installer.js", "iron.png", "jacquard-24-latin-400-normal.woff2",
      "jersey-25-latin-400-normal.woff2", "latest.json", "licenses.txt", "panel.svg", "stone.png",
      "style.css"]);
  assert.equal(manifest.revision, process.env.PROJECT_SOURCE_REV);
  assert.equal(new TextDecoder().decode(app.subarray(48, 80)).split("\0")[0], `installer1-${manifest.revision.slice(0, 16)}`);
  assert.equal(folder, `firmware/${manifest.revision}/`);
  await validatePayload(manifest, "app", app);
  await validatePayload(manifest, "install", full);
  await assert.rejects(loadBuild(path => path === "latest.json" ? get(path) : app), /Manifest changed/);
  assert.ok((await getStubJsonByChipName("ESP32-P4", 302)).decodedText.length);
});

test("both sites include the panel artwork, local fonts and their licenses", async () => {
  for (const site of ["guide", "installer"]) {
    const read = file => readFile(`../${site}/${file}`, "utf8");
    const css = await read("style.css");
    const html = await read("index.html");
    const sprites = await read("panel.svg");
    for (const [, id] of html.matchAll(/href="panel\.svg#([^"]+)"/g)) {
      assert.ok(sprites.includes(`<symbol id="${id}"`), `Missing ${id} in ${site}`);
    }
    for (const [, asset] of css.matchAll(/url\(([^)]+)\)/g)) {
      assert.ok((await readFile(`../${site}/${asset}`)).length);
    }
    const licenses = await read("licenses.txt");
    assert.match(licenses, /soft-type-jacquard/);
    assert.match(licenses, /soft-type-jersey/);
    assert.match(licenses, /SIL OPEN FONT LICENSE Version 1\.1/);
    assert.match(licenses, /Paul Miller \(https:\/\/paulmillr.com\)/);
  }
});

test("one staged artifact pins both verified images before USB and keeps the update app-only", async () => {
  const selection = await local(archive);
  assert.deepEqual(selection.manifest, manifest);
  assert.deepEqual(selection.get("app.bin"), app);
  assert.deepEqual(selection.get("install.bin"), full);
  assert.equal(selection.get("installer.js"), undefined);
  const unit = device();
  for (const offset of [0x2000, 0x9000, APP, DATA, END - 1]) unit.flash[offset] ^= 1;
  const expected = unit.flash.slice();
  expected.set(app, APP);
  const session = await prepare(unit, selection, "app", noop);
  assert.equal(unit.writes.length, 0);
  assert.deepEqual(unit.checksums, [[0x8000, 0xc00]]);
  await assert.rejects(session.flash(true, noop, noop), /Erase confirmation/);
  await session.flash(false, noop, noop);
  assert.deepEqual(unit.writes, [[APP, app.length]]);
  assert.deepEqual(unit.checksums, [[0x8000, 0xc00], [APP, app.length]]);
  assert.deepEqual(unit.flash, expected);
});

test("reject truncated, oversized, ambiguous, unsafe or mixed ZIPs before connecting", async () => {
  await assert.rejects(local(archive.subarray(0, -1)), /ZIP/);
  await assert.rejects(loadInstallerZip({ size: 40_000_001 }), /40 MB/);
  for (const [from, to] of [
    ["style.css", "panel.svg"], ["index.html", "../bad.txt"],
    [folder + "app.bin", `firmware/${"0".repeat(40)}/app.bin`],
  ]) {
    const copy = Buffer.from(archive);
    copy.write(to, copy.indexOf(from));
    copy.write(to, copy.lastIndexOf(from));
    await assert.rejects(local(copy), /ZIP/);
  }
  const damaged = Buffer.from(archive);
  const path = folder + "install.bin";
  // Make the CRC fields agree with each other but not the image.
  damaged[damaged.indexOf(path) - 30 + 14] ^= 1;
  damaged[damaged.lastIndexOf(path) - 46 + 16] ^= 1;
  await assert.rejects(local(damaged), /ZIP/);
  const understated = Buffer.from(archive);
  // Both headers claim one byte, but the compressed build pointer expands to more.
  understated.writeUInt32LE(1, understated.indexOf("latest.json") - 30 + 22);
  understated.writeUInt32LE(1, understated.lastIndexOf("latest.json") - 46 + 24);
  await assert.rejects(local(understated), /ZIP/);
});

test("hosted Update downloads only the app and rechecks the local image before consent", async () => {
  const unit = device();
  const requested = [];
  const hosted = { ...build, get: path => { requested.push(path); return app; } };
  const session = await prepare(unit, hosted, "app", noop);
  assert.deepEqual(requested, [folder + "app.bin"]);
  assert.equal(typeof session.flash, "function");
  for (const version of ["torchgate1-" + manifest.revision.slice(0, 16), "unknown-abcdef0123456789"]) {
    const payload = app.slice();
    payload.fill(0, 48, 80);
    payload.set(new TextEncoder().encode(version), 48);
    payload.set(new Uint8Array(await crypto.subtle.digest("SHA-256", payload.slice(0, -32))), payload.length - 32);
    const m = structuredClone(manifest);
    m.files.app.sha256 = await sha(payload);
    const check = prepare(unit, { ...build, manifest: m, get: () => payload }, "app", noop);
    if (version.startsWith("torchgate1-")) await check;
    else await assert.rejects(check, /Unknown save format/);
  }
  assert.deepEqual(unit.writes, []);
});

test("reject tampered metadata, paths, erase bounds and changed signed-off layout", async () => {
  const exact = structuredClone(manifest);
  exact.files.app.size = DATA - APP;
  await validateManifest(exact, manifest.revision);
  for (const mutate of [
    m => m.board = "sunton", m => m.target = "esp32c6", m => m.profile = "performance",
    m => m.files.app.size = DATA - APP + 1, m => m.files.app.size = 0, m => m.files.app.offset = 0,
    m => m.files.install.offset = APP, m => m.files.install.size++, m => m.files.app.path = "../app.bin",
    m => m.compatibility.saveFormat++, m => m.compatibility.engine = "a".repeat(64),
    m => m.compatibility.boot = "a".repeat(64), m => m.compatibility.layout = "a".repeat(64),
  ]) {
    const copy = structuredClone(manifest);
    mutate(copy);
    await assert.rejects(validateManifest(copy, manifest.revision));
  }
  const copy = structuredClone(manifest);
  copy.files.app.sha256 = "0".repeat(64);
  await assert.rejects(validatePayload(copy, "install", full), /differ/);
  const extra = full.slice();
  extra[0x9000] = 0;
  const altered = structuredClone(manifest);
  altered.files.install.sha256 = await sha(extra);
  await assert.rejects(validatePayload(altered, "install", extra), /outside install/);
});

test("a different installed table blocks Update, including a change to the last padding byte", async () => {
  const unit = device();
  unit.flash[0x8bff] ^= 1;
  await assert.rejects(prepare(unit, build, "app", noop), /Partition table differs/);
  assert.deepEqual(unit.writes, []);
  assert.deepEqual(unit.checksums, [[0x8000, 0xc00]]);
});

test("the local install image still requires the correct layout, engine data and bootloader", async () => {
  const bytes = full.slice();
  const m = structuredClone(manifest);
  bytes[0x8000] ^= 1;
  m.files.install.sha256 = await sha(bytes);
  await assert.rejects(validatePayload(m, "install", bytes), /partition table/);
  bytes[0x8000] ^= 1;
  bytes.set(await buildLittlefsImage([{ name: "kyra.dat", data: new Uint8Array([42]) }],
    END - DATA, { wasmBytes }), DATA);
  m.files.install.sha256 = await sha(bytes);
  await assert.rejects(validatePayload(m, "install", bytes), /kyra.dat/);
  bytes[0x2000] ^= 1;
  m.files.install.sha256 = await sha(bytes);
  await assert.rejects(validatePayload(m, "install", bytes), /bootloader/);
});

test("destructive install needs explicit consent and verifies the entire range without reading it back", async () => {
  const unit = device();
  unit.flash.fill(0);
  const session = await prepare(unit, build, "install", noop);
  assert.deepEqual(unit.checksums, []);
  await assert.rejects(session.flash(false, noop, noop), /Erase confirmation/);
  assert.equal(unit.writes.length, 0);
  await assert.rejects(session.flash(true, noop, () => unit.flash[END - 1] ^= 1), /checksum differs/);
  assert.deepEqual(unit.writes, [[0, END]]);
  assert.deepEqual(unit.checksums, unit.writes);
  await assert.rejects(session.flash(true, noop, noop), /Reconnect/);
});

test("interrupted update can retry only the cached app on the same compatible board", async () => {
  const unit = device();
  const session = await prepare(unit, build, "app", noop);
  let receipt;
  await assert.rejects(session.flash(false, value => { receipt = value; },
    () => unit.flash[APP] ^= 1), /checksum differs/);
  const offline = { ...build, get: () => assert.fail("retry must not re-fetch") };
  await assert.rejects(prepare(unit, offline, "install", noop, receipt));
  await assert.rejects(prepare(unit, offline, "app", noop, { ...receipt, id: "other" }));
  await assert.rejects(prepare(unit, offline, "app", noop, { ...receipt, hash: "0".repeat(64) }));
  unit.flash[0x8000] ^= 1;
  await assert.rejects(prepare(unit, offline, "app", noop, receipt), /Partition/);
  unit.flash[0x8000] ^= 1;
  const retry = await prepare(unit, offline, "app", noop, receipt);
  await assert.rejects(retry.flash(true, noop, noop), /Erase confirmation/);
  await retry.flash(false, noop, noop);
  assert.deepEqual(unit.writes, [[APP, app.length], [APP, app.length]]);
});

function rom() {
  const loader = new P4Loader({
    transport: { getInfo: () => "", baudrate: 921600 },
    terminal: { clean: noop, writeLine: noop, write: noop }, baudrate: 921600,
  });
  return Object.assign(loader, {
    chip: {
      CHIP_NAME: "ESP32-P4", IMAGE_CHIP_ID: 18, EFUSE_MAX_KEY: 5, getChipRevision: () => 302, postConnect: noop,
      usesUsbOtg: () => false, usesUsbJtagSerial: () => false, readMac: () => "02:00:00:00:00:01",
    },
    openAndSync: noop, identifyChip() { return this.chip; },
    readFlashId: () => 0x1940c8,
    checkCommand(name, command, bytes) {
      assert.equal(command, 0x0b);
      assert.equal(new DataView(bytes.buffer).getUint32(4, true), 32 * 1024 * 1024);
    },
    getSecurityInfo() { return this.infoResponse; },
    infoResponse: { flags: 0, chipId: 18, apiVersion: 3, flashCryptCnt: 0, keyPurposes: Array(7).fill(0) },
    runStub() { this.IS_STUB = true; },
  });
}

test("the pinned ROM parser distinguishes security blocks before loading the stub", async () => {
  function fromPacket(packet) {
    const parser = new ESPLoader({
      transport: { getInfo: () => "" }, terminal: { clean: noop, writeLine: noop, write: noop }, baudrate: 921600,
    });
    parser.command = async op => {
      assert.equal(op, 0x14);
      return [0, packet];
    };
    const loader = rom();
    loader.chip.EFUSE_MAX_KEY = parser.romFromChipId(18).EFUSE_MAX_KEY;
    loader.openAndSync = async () => { loader.secureDownloadMode = await parser.readSecureDownloadMode(); };
    loader.getSecurityInfo = () => parser.getSecurityInfo();
    return loader;
  }
  // 20 data bytes followed by the four P4 ROM status bytes.
  const packet = Uint8Array.of(0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 18, 0, 0, 0, 3, 0, 0, 0, 0, 0, 0, 0);
  const observed = packet.with(11, 0x13);
  for (const response of [packet, observed, packet.with(11, 255)]) {
    assert.equal((await fromPacket(response).identify()).revision, 302);
  }
  for (let index = 0; index < 6; index++) {
    const loader = fromPacket(observed.with(5 + index, 0x13));
    await assert.rejects(loader.identify(), new RegExp(`KEY${index} purpose 19`));
    assert.equal(loader.IS_STUB, false);
  }
  for (const [offset, value, reason] of [
    [0, 1, /secure boot/], [0, 4, /secure download mode/], [3, 128, /ROM flags 0x80000000/],
    [4, 3, /flash encryption counter 3/], [5, 1, /KEY0 purpose 1/], [10, 9, /KEY5 purpose 9/],
    [12, 13, /no matching chip type/],
  ]) {
    const loader = fromPacket(observed.with(offset, value));
    await assert.rejects(loader.identify(), reason);
    assert.equal(loader.IS_STUB, false);
  }
  await assert.rejects(fromPacket(new Uint8Array(16)).identify(), /no matching chip type/);
});

test("ROM identity and security fail closed before any flash operations", async () => {
  assert.equal((await rom().identify()).revision, 302);
  for (const mutate of [
    r => r.chip.CHIP_NAME = "ESP32-C6", r => r.chip.getChipRevision = () => 299,
    r => r.infoResponse.flags = 1, r => r.infoResponse.flashCryptCnt = 1, r => delete r.infoResponse.keyPurposes,
    r => delete r.infoResponse.flags, r => r.infoResponse.keyPurposes.pop(), r => delete r.infoResponse.keyPurposes[3],
    r => delete r.infoResponse.apiVersion, r => r.infoResponse.keyPurposes[6] = 256, r => delete r.infoResponse.keyPurposes[6],
    r => r.chip.EFUSE_MAX_KEY = 4, r => delete r.chip.EFUSE_MAX_KEY,
    r => delete r.secureDownloadMode, r => r.secureDownloadMode = true,
    r => r.chip.usesUsbOtg = () => true, r => r.infoResponse.chipId = null, r => r.syncStubDetected = true,
    r => r.checkCommand = () => { throw new Error("SPI setup failed"); },
  ]) {
    const loader = rom();
    mutate(loader);
    await assert.rejects(loader.identify());
  }
});

test("post-stub checks distinguish each blocker without revealing board identity", async () => {
  for (const [mutate, reason] of [
    [r => r.runStub = noop, /stub is not running/],
    [r => r.FLASH_WRITE_SIZE = 0x800, /block size/],
    [r => r.chip.readMac = () => r.IS_STUB ? "02:00:00:00:00:02" : "02:00:00:00:00:01", /identity changed/],
    [r => r.chip.readMac = () => {
      if (r.IS_STUB) throw Error("02:00:00:00:00:02");
      return "02:00:00:00:00:01";
    }, /recheck device identity/],
    [r => r.readFlashId = () => { throw Error("raw transport detail"); }, /SPI flash probe failed/],
    [r => r.readFlashId = () => 0x19401f, /Unsupported flash type/],
    [r => r.readFlashId = () => 0x7f40c8, /capacity code 0x7f/],
    [r => r.readFlashId = () => 0x1840c8, /Detected 16MB/],
    [r => r.readFlashId = () => 0x1a40c8, /Detected 64MB/],
  ]) {
    const loader = rom();
    mutate(loader);
    loader.checkCommand = () => assert.fail("SPI setup before confirming the board");
    await assert.rejects(loader.identify(), error => {
      assert.match(error.message, reason);
      assert.doesNotMatch(error.message, /02:00:|raw transport detail/);
      return true;
    });
  }
  const loader = rom();
  const { id } = await loader.identify();
  loader.readFlashId = () => 0x1840c8;
  await assert.rejects(loader.checkFlash(id), /Detected 16MB/);
  loader.readFlashId = () => 0x3940c8;
  await loader.checkFlash(id);
  await assert.rejects(loader.checkFlash("other"), /identity changed/);
  loader.readFlashId = () => 0xffff3f;
  await assert.rejects(loader.checkFlash(id), /no flash response/);
});

test("the pinned P4 packet parser checks exactly three RDID bytes even with signed SPI register values", async () => {
  for (const [words, reason] of [
    [[0x1940c8], null], [[0xff1940c8, 0x011940c8], null], [[0x801940c8, 0x1940c8], null],
    [[0xff1940c8, 0x1940ef], /disagree.*0xff1940c8.*0x001940ef/],
    [[0x011940c8, 0x1840c8], /disagree/], [[0xff1840c8], /Detected 16MB.*0xff1840c8/],
    [[0xfe7f40c8], /Unknown flash capacity/], [[0xff19401f], /Unsupported flash type/],
    [[0x80000000], /all zeros/], [[0xffffffff], /all ones/], [[0x01ffff3f], /no flash response/],
    [[0x801940ff], /invalid manufacturer/], [["missing status"], /probe failed/], [["failed status"], /probe failed/],
  ]) {
    const loader = rom();
    loader.chip = { ...loader.romFromChipId(18), ...loader.chip };
    loader.IS_STUB = true;
    delete loader.readFlashId;
    delete loader.checkCommand;
    loader.transport.flushInput = noop;
    let reply;
    const requests = [];
    loader.transport.write = packet => {
      const view = new DataView(packet.buffer, packet.byteOffset);
      const op = packet[1], address = view.getUint32(8, true);
      const word = op === 0x0a && address === 0x5008d058 ? words.shift() : 0;
      if (op === 0x09 && address === 0x5008d028) requests.push(view.getUint32(12, true) + 1);
      reply = Uint8Array.of(1, op, 2, 0, 0, 0, 0, 0, 0, 0);
      new DataView(reply.buffer).setUint32(4, typeof word === "number" ? word : 0x1940c8, true);
      if (word === "missing status") reply = reply.slice(0, 8);
      if (word === "failed status") reply[8] = 1;
    };
    loader.transport.read = () => reply;
    const expected = words.map(() => 24);
    const check = loader.checkFlash("02:00:00:00:00:01", { recover: !reason });
    if (reason) await assert.rejects(check, reason);
    else await check;
    assert.deepEqual(requests, expected);
    assert.equal(words.length, 0);
  }
});

test("only an invalid preflight ID can trigger one SPI reattach, NOR reset and fresh same-board probe", async () => {
  for (const [second, reason] of [
    [0x1940c8, null], [0, /all zeros/], [0xffffff, /all ones/], [0xffff3f, /no flash response/],
    [0x1011940c8, /Invalid SPI register/], [-0x100000001, /Invalid SPI register/],
    [NaN, /Invalid SPI register/], [0x1940c8 + 0.5, /Invalid SPI register/],
    [0x194000, /invalid manufacturer/], [0x1940ff, /invalid manufacturer/],
    [0x1840c8, /Detected 16MB/], [0x7f40c8, /Unknown flash capacity/],
    ["changed", /Device identity changed/], ["attach failed", /reinitialize SPI/],
  ]) {
    const loader = rom();
    const events = [];
    loader.transport.drainInput = () => events.push("drain");
    loader.chip.readMac = () => {
      events.push("identity");
      return second === "changed" && events.includes(0x99) ? "02:00:00:00:00:02" : "02:00:00:00:00:01";
    };
    loader.checkCommand = (_, op, data) => {
      if (op === 0x0b) return events.push("setup");
      assert.equal(op, 0x0d);
      assert.deepEqual(data, new Uint8Array(4));
      events.push("attach");
      if (second === "attach failed") throw new Error("SPI attach failed");
    };
    delete loader.readFlashId;
    loader.runSpiflashCommand = (op, data, bits) => {
      events.push(op);
      assert.equal(data.length, 0);
      assert.equal(bits, op === 0x9f ? 24 : 0);
      return events.includes(0x99) ? second : 0xffff3f;
    };
    if (reason) await assert.rejects(loader.identify(), reason);
    else await loader.identify();
    const expected = ["identity", "identity", 0x9f, "drain", "attach"];
    if (second !== "attach failed") expected.push(0x66, 0x99, "identity");
    if (second !== "attach failed" && second !== "changed") expected.push(0x9f);
    if (!reason) expected.push("setup");
    assert.deepEqual(events, expected);
  }
});

test("Web Serial restarts a noisy preflight at a lower speed but never retries a security block", async () => {
  for (const [rates, noise, persistent] of [
    [[921600]], [[921600, 460800]], [[921600, 460800, 230400]],
    [[921600, 460800], true], [[921600, 460800, 230400], true],
    [[921600, 460800, 230400, 115200], true], [[921600, 460800, 230400, 115200], true, true],
  ]) {
    const opens = [], commands = [], phases = [];
    const port = {
      getInfo: () => ({ usbVendorId: 0x1a86, usbProductId: 0x55d3 }),
      setSignals: noop,
      async open({ baudRate }) {
        opens.push(baudRate);
        if (!noise && baudRate === 460800 && rates.length === 3) throw new DOMException("Unsupported rate", "NetworkError");
        let input;
        this.readable = new ReadableStream({ start(controller) { input = controller; } });
        this.writable = new WritableStream({ write(frame) {
          const op = frame[2];
          commands.push([baudRate, op]);
          if (!noise && baudRate !== rates.at(-1)) return;
          if (op === 8) {
            for (let i = 0; i < 8; i++) input.enqueue(Uint8Array.of(192, 1, op, 4, 0, 1, 0, 0, 0, 0, 0, 0, 0, 192));
          } else if (op === 0x14) {
            if (persistent || baudRate !== rates.at(-1)) {
              input.enqueue(Uint8Array.of(0, 192, 1, op, 0, 192));
              return;
            }
            const info = new Uint8Array(24);
            info[0] = 1;
            info[12] = 18;
            input.enqueue(Uint8Array.of(192, 1, op, info.length, 0, 0, 0, 0, 0, ...info, 192));
          }
        } });
      },
      async close() { this.readable = this.writable = null; },
    };
    const trace = new SerialTrace();
    const unit = makeDevice(port, trace);
    await assert.rejects(unit.identify(message => phases.push(message)), persistent ? /Serial link failed/ : /secure boot/);
    assert.equal(unit.checkpoint, `ROM security (${rates.join(" → ")} baud)`);
    assert.equal(unit.baudrate, rates.at(-1));
    await unit.close();
    assert.deepEqual(opens, rates);
    assert.deepEqual(commands.filter(([, op]) => op !== 8), (noise ? rates : rates.slice(-1)).map(rate => [rate, 0x14]));
    assert.equal(phases.filter(message => message.includes("fallback")).length, rates.length - 1);
    const report = trace.lines.join("\n");
    assert.equal(report.match(/Requested /g).length, rates.length);
    if (noise) assert.match(report, /ROM security: invalid packet head \(0x0\)/);
    if (!persistent) assert.match(report, /ROM security: security check blocked/);
    if (!noise && rates.length > 1) assert.match(report, /resets 1, SYNC 5; 5x timeout before packet after 0\/8 replies/);
    if (!noise && rates.length === 3) assert.match(report, /Requested 460800, configured none .*Port open: NetworkError/);
    assert.doesNotMatch(report, /secure boot|flags|0x1a86|0x55d3|Unsupported rate/);
  }
});

test("the pinned transport records partial SYNC replies and a clean 230400 recovery without writing", async () => {
  const opens = [];
  const port = {
    getInfo: () => ({}),
    setSignals: noop,
    async open({ baudRate }) {
      opens.push(baudRate);
      let input;
      this.readable = new ReadableStream({ start(controller) { input = controller; } });
      this.writable = new WritableStream({ write(frame) {
        const op = frame[2];
        const reply = (word = 0, data = []) => {
          const packet = Uint8Array.of(192, 1, op, data.length + 2, 0, 0, 0, 0, 0, ...data, 0, 0, 192);
          new DataView(packet.buffer).setUint32(5, word, true);
          input.enqueue(packet);
        };
        if (op === 8) {
          for (let i = 0; i < (baudRate === 921600 ? 3 : 8); i++) reply(1);
          if (baudRate === 921600) input.enqueue(Uint8Array.of(0));
        } else if (op === 0x14) {
          const info = new Uint8Array(20);
          info[12] = 18;
          reply(0, info);
        } else if (op === 10) {
          const address = new DataView(frame.buffer, frame.byteOffset).getUint32(9, true);
          reply(({ 0x5012d04c: 0x32, 0x5012d044: 0x0101, 0x5012d048: 0x0200,
            0x5012d034: 65536, 0x501153fc: 3, 0x5008d058: 0x1940c8 })[address] ?? 0);
        } else if (op === 5 && baudRate === 460800) input.enqueue(Uint8Array.of(0));
        else if (op === 6) {
          reply();
          input.enqueue(Uint8Array.of(192, 79, 72, 65, 73, 192));
        } else if ([5, 7, 9, 11].includes(op)) reply();
        else assert.fail(`unexpected command ${op}`);
      } });
    },
    async close() { this.readable = this.writable = null; },
  };
  const trace = new SerialTrace();
  const unit = makeDevice(port, trace);
  try {
    const board = await unit.identify();
    assert.equal(board.revision, 302);
    assert.deepEqual(opens, [921600, 460800, 230400]);
    assert.equal(unit.baudrate, 230400);
    const report = trace.lines.join("\n");
    assert.match(report, /5x invalid packet head \(0x0\) after 3\/8 replies/);
    assert.match(report, /RAM stub: invalid packet head \(0x0\)/);
    assert.match(report, /Requested 230400, configured 230400 .*link OK/);
    assert.match(report, /P4 identity \d+, Flash power \d+, RAM stub \d+, Flash ID \d+, Flash setup \d+/);
    assert.ok(!report.includes(board.id));
  } finally {
    await unit.close();
  }
});

test("a changed board blocks the new attempt before the stub", async () => {
  const loader = rom();
  await assert.rejects(loader.identify(1, "02:00:00:00:00:02"), /identity changed/);
  assert.equal(loader.IS_STUB, false);
});

test("a lost write acknowledgment never replays a flash block", async () => {
  const loader = rom();
  let sent = 0;
  delete loader.checkCommand;
  loader.transport.flushInput = noop;
  loader.transport.write = () => sent++;
  loader.transport.read = () => { throw new Error("Lost acknowledgment"); };
  await assert.rejects(loader.flashDeflBlock(Uint8Array.of(1), 0, 100), /Lost acknowledgment/);
  assert.equal(sent, 1);
});

test("a rejected port never proceeds to board checks or retries denied access", async () => {
  for (const denied of [true, false]) {
    const opens = [];
    const unit = makeDevice({
      getInfo: () => ({}),
      async open({ baudRate }) {
        opens.push(baudRate);
        throw new DOMException("Can't open", denied ? "SecurityError" : "NotSupportedError");
      },
    });
    await assert.rejects(unit.identify(), denied ? /Can't open/ : /921600, 460800, 230400 or 115200 baud/);
    assert.deepEqual(opens, denied ? [921600] : [921600, 460800, 230400, 115200]);
  }
});

test("trace retains reset and browser error categories but never browser or ROM payload text", async () => {
  const trace = new SerialTrace();
  const detail = "02:aa:bb:cc:dd:ee /tmp/private.zip";
  const unit = makeDevice({
    getInfo: () => ({}),
    async open() {
      this.readable = new ReadableStream();
      this.writable = new WritableStream();
    },
    async setSignals() { throw new DOMException(detail, "SecurityError"); },
    async close() { this.readable = this.writable = null; },
  }, trace);
  await assert.rejects(unit.identify(), { name: "SecurityError" });
  await unit.close();
  trace.failure("RAM stub", new Error(`Failed to start stub. Unexpected response ${detail}`));
  trace.failure("USB close", new Error(detail));
  const report = trace.lines.join("\n");
  assert.match(report, /Reset: SecurityError\n  resets 1, SYNC 0/);
  assert.match(report, /RAM stub: unexpected stub greeting/);
  assert.doesNotMatch(report, /460800|02:aa|private|Unexpected response/);
});

test("Update uses only the stub checksum for the table and distinguishes missing evidence from a mismatch", async () => {
  const loader = rom();
  delete loader.checkCommand;
  loader.IS_STUB = true;
  const unit = device();
  unit.digest = loader.digest.bind(loader);
  const checksum = createHash("md5").update(full.subarray(0x8000, 0x8c00)).digest();
  const commands = [];
  let reply = Uint8Array.of(...checksum, 0, 0);
  loader.command = async (op, data) => {
    const params = new DataView(data.buffer);
    commands.push([op, params.getUint32(0, true), params.getUint32(4, true)]);
    if (!reply) throw new Error("No serial data received.");
    return [0, reply];
  };
  await prepare(unit, build, "app", noop);
  assert.deepEqual(commands, [[0x13, 0x8000, 0xc00]]);
  reply = new Uint8Array(18);
  await assert.rejects(prepare(unit, build, "app", noop), /Partition table differs/);
  for (reply of [null, new Uint8Array(17), Uint8Array.of(...checksum, 1, 0)]) {
    await assert.rejects(prepare(unit, build, "app", noop), /Couldn’t get the partition table checksum/);
  }
  assert.deepEqual(unit.writes, []);
});

test("the pinned stub command verifies exactly the write range and rejects missing or malformed evidence", async () => {
  const loader = rom();
  delete loader.checkCommand;
  await assert.rejects(loader.digest(0, END), /stub unavailable/);
  loader.IS_STUB = true;
  for (const [address, payload] of [[APP, app], [0, full]]) {
    const checksum = createHash("md5").update(payload).digest();
    const commands = [];
    loader.command = async (op, data) => {
      const params = new DataView(data.buffer);
      commands.push([op, params.getUint32(0, true), params.getUint32(4, true)]);
      return [0, Uint8Array.of(...checksum, 0, 0)];
    };
    assert.equal(await loader.digest(address, payload.length), checksum.toString("hex"));
    assert.deepEqual(commands, [[0x13, address, payload.length]]);
    for (const response of [new Uint8Array(17), Uint8Array.of(...checksum, 1, 0)]) {
      loader.command = async () => [0, response];
      await assert.rejects(loader.digest(address, payload.length), /on-board checksum/);
    }
  }
  loader.command = async () => { throw new Error("No serial data received."); };
  await assert.rejects(loader.digest(0, END), /on-board checksum/);
});

test("startup requires the expected revision plus selector evidence", async () => {
  const log = `beholder: source=${manifest.revision} idf=v6.1.1 target=esp32p4`;
  assert.equal(bootStatus(log, manifest.revision), "revision");
  const ready = `${log}\nbeholder: display initialization: ESP_OK\nbeholder: touch initialization: ESP_OK\n` +
    "beholder: engine-data LittleFS mounted:\nbeholder: game scan: 1/2 found in 2 ms\nboot-ui: eob2:";
  assert.equal(bootStatus(ready, manifest.revision), "ready");
  assert.equal(bootStatus(ready.replace("1/2", "0/2"), manifest.revision), "revision");
  assert.equal(bootStatus(ready, "0".repeat(40)), "unknown");
});
