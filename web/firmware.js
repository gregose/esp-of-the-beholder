// SPDX-License-Identifier: GPL-3.0-or-later
import { openLittlefsImage } from "@wasm-os/mklfs";
import wasmBytes from "@wasm-os/mklfs/assets/mklfs.wasm";

export const APP = 0x10000;
export const DATA = 0xc10000;
export const END = DATA + 0x800000;
export const WRITE_BLOCK = 0x4000;
export const BOARD = "waveshare-esp32-p4-wifi6-touch-lcd-5";
const LAYOUT = "da26ada3155607e6c6bf9f0e891e733eaec7cd91262cc3903cd32c05fbbdcaa5";
const ENGINE = "6b2cc168d3201305039e78bc067f3cd10c1267d3c12a8aad12ab0656920318a8";
const BOOT = "39b4fd96942e50e08d05e33ce10f1b9b8aff7a65a7eb7da7dd7fbb79d31aca6a";
// These app-only builds were installed over the same original bootloader.
const ORIGINAL_BOOT = "5e7935675bb4f17e78fc8967601ba899e02a81af2318c95d8f3f34fc282241eb";
const PREVIOUS = [
  {
    revision: "478597bbaa6a6f3e93c985ee9510e84b02a4a9cc",
    size: 4549744,
    sha256: "a6e1b628507c7ed7bec3e7cdb0c32481492348ef27642a1a442920f5543754b7",
  },
  {
    revision: "2e24397608b03e44780b495ca287a916adfffa79",
    size: 4552704,
    sha256: "902e76557d5cfe42058628e5b316b79e3bc2e685d63b9c759d4cb36ddb7260cb",
  },
  {
    revision: "0074df76b58bcf608c6665b532059c2b0d235d32",
    size: 4553248,
    sha256: "14bbfa46511750c5a888e2bdfb88135b1427ffa96cc0b2ae1b92a72996211a93",
  },
];
const SHA = /^[a-f0-9]{64}$/;
const REVISION = /^[a-f0-9]{40}$/;

export function requireCheck(ok, message) {
  if (!ok) throw new Error(message);
}

function hex(bytes) {
  return Array.from(bytes, b => b.toString(16).padStart(2, "0")).join("");
}

export async function sha(bytes) {
  return hex(new Uint8Array(await crypto.subtle.digest("SHA-256", bytes)));
}

const text = new TextDecoder();
const encoded = new TextEncoder();

export async function validateManifest(m, revision) {
  const invalid = "Unrecognized build. Get a fresh installer.";
  requireCheck(m?.format === 1 && m.board === BOARD && m.target === "esp32p4" &&
    m.profile === "debug" && typeof revision === "string" && REVISION.test(revision) && m.revision === revision, invalid);
  const c = m.compatibility;
  requireCheck(c?.layout === LAYOUT && c.engine === ENGINE && c.saveFormat === 1 &&
    c.boot === BOOT && c.id === await sha(encoded.encode(`1:${BOOT}:${LAYOUT}:${ENGINE}`)), invalid);
  for (const mode of ["app", "install"]) {
    const f = m.files?.[mode];
    requireCheck(f?.path === `${mode}.bin` && typeof f.sha256 === "string" && SHA.test(f.sha256) && Number.isSafeInteger(f.size) &&
      (mode === "app" ? f.offset === APP && f.size > 0 && Math.ceil(f.size / WRITE_BLOCK) * WRITE_BLOCK <= DATA - APP
        : f.offset === 0 && f.size === END), invalid);
  }
  return m;
}

export async function loadBuild(get) {
  const pointer = JSON.parse(text.decode(await get("latest.json")));
  if (pointer.channel === "guide") return null;
  requireCheck(pointer.channel === "installer" && REVISION.test(pointer.revision) && SHA.test(pointer.sha256),
    "Invalid build pointer. Download a fresh installer.");
  const folder = `firmware/${pointer.revision}/`;
  const bytes = await get(folder + "manifest.json");
  requireCheck(await sha(bytes) === pointer.sha256, "Manifest changed. Reload before connecting.");
  const manifest = await validateManifest(JSON.parse(text.decode(bytes)), pointer.revision);
  return { folder, manifest, get };
}

export async function loadLocal(files) {
  const chosen = new Map(Array.from(files, file => [file.name, file]));
  const invalid = "Choose manifest.json, app.bin and install.bin together from one build.";
  const meta = chosen.get("manifest.json");
  requireCheck(files.length === 3 && chosen.size === 3 && meta?.size <= 8192, invalid);
  const raw = new Uint8Array(await meta.arrayBuffer());
  const parsed = JSON.parse(text.decode(raw));
  const manifest = await validateManifest(parsed, parsed.revision);
  const payloads = new Map();
  for (const mode of ["app", "install"]) {
    const spec = manifest.files[mode];
    const file = chosen.get(spec.path);
    requireCheck(file?.size === spec.size, invalid);
    const bytes = new Uint8Array(await file.arrayBuffer());
    await validatePayload(manifest, mode, bytes);
    payloads.set(file.name, bytes);
  }
  return { folder: "", manifest, digest: await sha(raw), get: name => payloads.get(name) };
}

function view(bytes) {
  return new DataView(bytes.buffer, bytes.byteOffset, bytes.length);
}

// ESP-IDF stores a 24-byte header, segment records, padded checksum and appended SHA-256.
async function imageSize(read, limit) {
  const header = await read(0, 24);
  const h = view(header);
  requireCheck(header[0] === 0xe9 && header[1] > 0 && header[1] <= 16 && header[23] === 1 &&
    h.getUint16(12, true) === 18 && h.getUint16(15, true) === 300 && h.getUint16(17, true) === 399,
    "Not a supported ESP32-P4 v3 image.");
  let end = 24;
  for (let n = 0; n < header[1]; n++) {
    requireCheck(end + 8 <= limit, "Invalid segment address.");
    const segment = await read(end, 8);
    end += 8 + view(segment).getUint32(4, true);
  }
  const size = Math.ceil((end + 1) / 16) * 16 + 32;
  requireCheck(size <= limit, "Image extends past its partition.");
  return size;
}

async function checkImage(bytes) {
  const length = await imageSize((start, count) => bytes.subarray(start, start + count), bytes.length);
  requireCheck(await sha(bytes.subarray(0, length - 32)) === hex(bytes.subarray(length - 32, length)),
    "Image checksum failed. Do not use first install for recovery.");
  return length;
}

async function checkApp(bytes) {
  requireCheck(await checkImage(bytes) === bytes.length && view(bytes).getUint32(32, true) === 0xabcd5432 &&
    text.decode(bytes.subarray(80, 112)).split("\0")[0] === "esp_of_the_beholder", "Unknown application.");
  const version = text.decode(bytes.subarray(48, 80)).split("\0")[0];
  // Earlier private installers used a different prefix for the same save format.
  const match = /^(?:installer1|torchgate1)-([0-9a-f]{16})$/.exec(version);
  requireCheck(match, "Unknown save format or build. See USB help.");
  return match[1];
}

export async function checkEngine(bytes, fresh) {
  requireCheck(bytes.length === END - DATA, "Incomplete engine-data read.");
  const fs = await openLittlefsImage(bytes, { wasmBytes });
  if (fresh) {
    const entries = fs.list();
    requireCheck(entries.length === 1 && entries[0].path === "kyra.dat" && entries[0].type === "file",
      "Unexpected files in the install image.");
  }
  requireCheck(await sha(fs.readFile("kyra.dat")) === ENGINE,
    "Incompatible kyra.dat. See USB help.");
}

async function checkLayout(bytes, m, fresh) {
  requireCheck(await sha(bytes.subarray(0x6000, 0x6c00)) === LAYOUT,
    "Partition table differs. Do not overwrite your saves.");
  const boot = bytes.subarray(0, 0x6000);
  const fingerprint = await sha(boot);
  requireCheck(fingerprint === m.compatibility.boot || (!fresh && fingerprint === ORIGINAL_BOOT),
    "Unrecognized bootloader. Use USB help.");
  await checkImage(boot);
  return fingerprint;
}

export async function validatePayload(m, mode, bytes) {
  await validateManifest(m, m.revision);
  requireCheck(mode === "app" || mode === "install", "Invalid write mode.");
  const file = m.files[mode];
  requireCheck(bytes.length === file.size && await sha(bytes) === file.sha256,
    "Image size or SHA-256 mismatch. Get a fresh build.");
  let app = bytes;
  if (mode === "install") {
    await checkLayout(bytes.subarray(0x2000, 0x8c00), m, true);
    await checkEngine(bytes.subarray(DATA), true);
    app = bytes.subarray(APP, APP + m.files.app.size);
    requireCheck(await sha(app) === m.files.app.sha256, "The two app images differ.");
    for (const [start, stop] of [[0, 0x2000], [0x8c00, APP], [APP + app.length, DATA]]) {
      requireCheck(bytes.subarray(start, stop).every(b => b === 0xff), "Unexpected data outside install partitions.");
    }
  }
  requireCheck(await checkApp(app) === m.revision.slice(0, 16), "App revision differs.");
}

export function previousRevision(boot, size, fingerprint) {
  if (boot !== ORIGINAL_BOOT) return;
  return PREVIOUS.find(entry => entry.size === size && entry.sha256 === fingerprint)?.revision;
}

export async function inspectUpdate(read, m, retry, progress) {
  const boot = await checkLayout(await read(0x2000, 0x6c00), m, false);
  const engine = await read(DATA, END - DATA, progress);
  await checkEngine(engine, false);
  if (retry) {
    requireCheck(retry.boot === boot, "Bootloader changed since the interrupted update.");
    return { revision: "Interrupted update", current: false, boot };
  }
  const size = await imageSize((offset, count) => read(APP + offset, count), DATA - APP);
  const app = await read(APP, size, progress);
  const fingerprint = await sha(app);
  const previous = previousRevision(boot, size, fingerprint);
  if (previous) return { revision: previous.slice(0, 16), current: false, boot };
  const revision = await checkApp(app);
  return { revision, current: fingerprint === m.files.app.sha256, boot };
}
