// SPDX-License-Identifier: GPL-3.0-or-later
import { md5 } from "@noble/hashes/legacy.js";
import { openLittlefsImage } from "@wasm-os/mklfs";
import wasmBytes from "@wasm-os/mklfs/assets/mklfs.wasm";

export const APP = 0x10000;
export const TABLE = 0x8000;
export const TABLE_SIZE = 0xc00;
export const DATA = 0xc10000;
export const END = DATA + 0x800000;
export const WRITE_BLOCK = 0x4000;
export const BOARD = "waveshare-esp32-p4-wifi6-touch-lcd-5";
// The same canonical ESP-IDF table, including padding: SHA-256 for images, MD5 for the stub.
const LAYOUT = "da26ada3155607e6c6bf9f0e891e733eaec7cd91262cc3903cd32c05fbbdcaa5";
export const TABLE_MD5 = "f72a6d291eaee82f1f931316504f3924";
const ENGINE = "6b2cc168d3201305039e78bc067f3cd10c1267d3c12a8aad12ab0656920318a8";
const BOOT = "39b4fd96942e50e08d05e33ce10f1b9b8aff7a65a7eb7da7dd7fbb79d31aca6a";
const SHA = /^[a-f0-9]{64}$/;
const REVISION = /^[a-f0-9]{40}$/;
const RELEASE = /^fw-\d{8}-[a-f0-9]{12}$/;
export const payloadName = (release, mode) => `esp-of-the-beholder-${release}-${mode}.bin`;

export function requireCheck(ok, message) {
  if (!ok) throw new Error(message);
}

function hex(bytes) {
  return Array.from(bytes, b => b.toString(16).padStart(2, "0")).join("");
}

export async function sha(bytes) {
  return hex(new Uint8Array(await crypto.subtle.digest("SHA-256", bytes)));
}

// SPI_FLASH_MD5 is the stub's transfer checksum, not a source signature.
export function flashDigest(bytes) {
  return hex(md5(bytes));
}

const text = new TextDecoder();
const encoded = new TextEncoder();

export async function validateManifest(m, revision) {
  const invalid = "Unrecognized build. Get a fresh installer.";
  requireCheck(m?.format === 1 && m.board === BOARD && m.target === "esp32p4" &&
    m.profile === "debug" && typeof revision === "string" && REVISION.test(revision) && m.revision === revision &&
    typeof m.release === "string" && RELEASE.test(m.release) && m.release.endsWith(`-${revision.slice(0, 12)}`), invalid);
  const c = m.compatibility;
  requireCheck(c?.layout === LAYOUT && c.engine === ENGINE && c.saveFormat === 1 &&
    c.boot === BOOT && c.id === await sha(encoded.encode(`1:${BOOT}:${LAYOUT}:${ENGINE}`)), invalid);
  for (const mode of ["app", "install"]) {
    const f = m.files?.[mode];
    requireCheck(f?.path === payloadName(m.release, mode) && typeof f.sha256 === "string" && SHA.test(f.sha256) && Number.isSafeInteger(f.size) &&
      (mode === "app" ? f.offset === APP && f.size > 0 && Math.ceil(f.size / WRITE_BLOCK) * WRITE_BLOCK <= DATA - APP
        : f.offset === 0 && f.size === END), invalid);
  }
  return m;
}

export async function loadBuild(get) {
  const pointer = JSON.parse(text.decode(await get("latest.json")));
  if (pointer?.channel === "guide") return null;
  requireCheck(pointer?.channel === "installer" && typeof pointer.revision === "string" &&
    REVISION.test(pointer.revision) && typeof pointer.sha256 === "string" && SHA.test(pointer.sha256) &&
    typeof pointer.release === "string" && RELEASE.test(pointer.release) &&
    pointer.release.endsWith(`-${pointer.revision.slice(0, 12)}`),
    "Invalid build pointer. Download a fresh installer.");
  const folder = `firmware/${pointer.revision}/`;
  const bytes = await get(folder + "manifest.json");
  requireCheck(await sha(bytes) === pointer.sha256, "Manifest changed. Reload before connecting.");
  const manifest = await validateManifest(JSON.parse(text.decode(bytes)), pointer.revision);
  requireCheck(manifest.release === pointer.release, "Invalid build pointer. Download a fresh installer.");
  return { folder, manifest, release: pointer.release, get };
}

function view(bytes) {
  return new DataView(bytes.buffer, bytes.byteOffset, bytes.length);
}

// ESP-IDF stores a 24-byte header, segment records, padded checksum and appended SHA-256.
async function checkImage(bytes) {
  const h = view(bytes);
  requireCheck(bytes[0] === 0xe9 && bytes[1] > 0 && bytes[1] <= 16 && bytes[23] === 1 &&
    h.getUint16(12, true) === 18 && h.getUint16(15, true) === 300 && h.getUint16(17, true) === 399,
    "Not a supported ESP32-P4 v3 image.");
  let end = 24;
  for (let n = 0; n < bytes[1]; n++) {
    requireCheck(end + 8 <= bytes.length, "Invalid segment address.");
    end += 8 + h.getUint32(end + 4, true);
  }
  const length = Math.ceil((end + 1) / 16) * 16 + 32;
  requireCheck(length <= bytes.length, "Image extends past its partition.");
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

async function checkEngine(bytes) {
  const fs = await openLittlefsImage(bytes, { wasmBytes });
  const entries = fs.list();
  requireCheck(entries.length === 1 && entries[0].path === "kyra.dat" && entries[0].type === "file",
    "Unexpected files in the install image.");
  requireCheck(await sha(fs.readFile("kyra.dat")) === ENGINE,
    "Incompatible kyra.dat. See USB help.");
}

export async function validatePayload(m, mode, bytes) {
  await validateManifest(m, m.revision);
  requireCheck(mode === "app" || mode === "install", "Invalid write mode.");
  const file = m.files[mode];
  requireCheck(bytes.length === file.size && await sha(bytes) === file.sha256,
    "Image size or SHA-256 mismatch. Get a fresh build.");
  let app = bytes;
  if (mode === "install") {
    const table = bytes.subarray(TABLE, TABLE + TABLE_SIZE);
    requireCheck(await sha(table) === LAYOUT && flashDigest(table) === TABLE_MD5,
      "Unexpected partition table in the selected firmware.");
    const boot = bytes.subarray(0x2000, TABLE);
    requireCheck(await sha(boot) === BOOT, "Unrecognized bootloader in the selected firmware.");
    await checkImage(boot);
    await checkEngine(bytes.subarray(DATA));
    app = bytes.subarray(APP, APP + m.files.app.size);
    requireCheck(await sha(app) === m.files.app.sha256, "The two app images differ.");
    for (const [start, stop] of [[0, 0x2000], [TABLE + TABLE_SIZE, APP], [APP + app.length, DATA]]) {
      requireCheck(bytes.subarray(start, stop).every(b => b === 0xff), "Unexpected data outside install partitions.");
    }
  }
  requireCheck(await checkApp(app) === m.revision.slice(0, 16), "App revision differs.");
}
