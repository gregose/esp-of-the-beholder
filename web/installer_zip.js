// SPDX-License-Identifier: GPL-3.0-or-later
import { Inflate } from "pako";
import crc32 from "pako/lib/zlib/crc32.js";
import { loadBuild, requireCheck, validatePayload } from "./firmware.js";

const invalid = "Invalid firmware ZIP. Download a fresh copy from Builds.";
const maxBytes = 40_000_000;
const asset = /^[a-zA-Z0-9_-]+\.(?:js|css|html|png|jpg|svg|txt|woff2)$/;
const firmware = /^firmware\/(?:[a-f0-9]{40}\/(?:manifest\.json|esp-of-the-beholder-fw-\d{8}-[a-f0-9]{12}-(?:app|install)\.bin)?)?$/;

async function read(file, start, length) {
  requireCheck(start >= 0 && length >= 0 && start + length <= file.size, invalid);
  return new DataView(await file.slice(start, start + length).arrayBuffer());
}

function nameAt(view, offset, length) {
  requireCheck(length > 0 && length <= 128 && offset + length <= view.byteLength, invalid);
  return String.fromCharCode(...new Uint8Array(view.buffer, offset, length));
}

// Only the single-disk ZIP32 layout used by the Actions artifact. Never extract paths.
async function directory(file) {
  requireCheck(file.size <= maxBytes, "Firmware ZIP exceeds 40 MB.");
  const end = await read(file, file.size - 22, 22);
  const count = end.getUint16(10, true);
  const size = end.getUint32(12, true);
  const start = end.getUint32(16, true);
  requireCheck(end.getUint32(0, true) === 0x06054b50 && end.getUint32(4, true) === 0 &&
    end.getUint16(8, true) === count && count >= 4 && count <= 64 && size <= 65536 &&
    start + size === file.size - 22 && end.getUint16(20, true) === 0, invalid);
  const dir = await read(file, start, size);
  const entries = new Map();
  let pos = 0, total = 0;
  for (let i = 0; i < count; i++) {
    requireCheck(pos + 46 <= size && dir.getUint32(pos, true) === 0x02014b50, invalid);
    const name = nameAt(dir, pos + 46, dir.getUint16(pos + 28, true));
    const flags = dir.getUint16(pos + 8, true);
    const method = dir.getUint16(pos + 10, true);
    const crc = dir.getUint32(pos + 16, true);
    const packed = dir.getUint32(pos + 20, true);
    const length = dir.getUint32(pos + 24, true);
    const type = dir.getUint32(pos + 38, true) >>> 28;
    const offset = dir.getUint32(pos + 42, true);
    total += length;
    requireCheck((name === "latest.json" || asset.test(name) || firmware.test(name)) &&
      !entries.has(name.toLowerCase()) && dir.getUint16(pos + 34, true) === 0 && (flags & ~0x080e) === 0 &&
      (method === 8 || (method === 0 && packed === length)) && total <= maxBytes &&
      (name.endsWith("/") ? length === 0 && (!type || type === 4) : !type || type === 8), invalid);
    entries.set(name.toLowerCase(), { name, flags, method, crc, packed, length, offset });
    pos += 46 + name.length + dir.getUint16(pos + 30, true) + dir.getUint16(pos + 32, true);
  }
  requireCheck(pos === size, invalid);

  // Reconcile local headers and streaming data descriptors, disallowing overlaps and hidden entries.
  let next = 0;
  for (const entry of [...entries.values()].sort((a, b) => a.offset - b.offset)) {
    const { offset, name, flags, method, crc, packed, length } = entry;
    requireCheck(offset === next, invalid);
    const header = await read(file, offset, 30 + name.length);
    requireCheck(header.getUint32(0, true) === 0x04034b50 && header.getUint16(6, true) === flags &&
      header.getUint16(8, true) === method && nameAt(header, 30, header.getUint16(26, true)) === name, invalid);
    entry.start = offset + 30 + name.length + header.getUint16(28, true);
    next = entry.start + packed;
    const matches = (view, at) => view.getUint32(at, true) === crc &&
      view.getUint32(at + 4, true) === packed && view.getUint32(at + 8, true) === length;
    if (flags & 8) {
      requireCheck(matches(header, 14) || (header.getUint32(14, true) === 0 &&
        header.getUint32(18, true) === 0 && header.getUint32(22, true) === 0), invalid);
      const descriptor = await read(file, next, 16);
      const signature = descriptor.getUint32(0, true) === 0x08074b50;
      requireCheck(matches(descriptor, signature ? 4 : 0), invalid);
      next += signature ? 16 : 12;
    } else {
      requireCheck(matches(header, 14), invalid);
    }
  }
  requireCheck(next === start, invalid);
  return entries;
}

async function unpack(file, entry, limit) {
  requireCheck(entry && entry.length > 0 && entry.length <= limit, invalid);
  const input = new Uint8Array((await read(file, entry.start, entry.packed)).buffer);
  let bytes = input;
  if (entry.method === 8) {
    const inflater = new Inflate({ raw: true });
    bytes = new Uint8Array(entry.length);
    let used = 0;
    inflater.onData = chunk => {
      requireCheck(used + chunk.length <= bytes.length, invalid);
      bytes.set(chunk, used);
      used += chunk.length;
    };
    requireCheck(inflater.push(input, true) && inflater.ended && inflater.strm.avail_in === 0 &&
      used === bytes.length, invalid);
  }
  requireCheck((crc32(0, bytes, bytes.length, 0) >>> 0) === entry.crc, invalid);
  return bytes;
}

export async function loadInstallerZip(file) {
  const entries = await directory(file);
  const build = await loadBuild(path => unpack(file, entries.get(path), 8192));
  requireCheck(build, invalid);
  const { folder, manifest, release } = build;
  for (const name of entries.keys()) {
    requireCheck(!name.startsWith("firmware/") || name === "firmware/" || name.startsWith(folder), invalid);
  }
  const payloads = new Map();
  for (const mode of ["app", "install"]) {
    const spec = manifest.files[mode];
    const entry = entries.get(folder + spec.path);
    requireCheck(entry?.length === spec.size, invalid);
    const bytes = await unpack(file, entry, spec.size);
    await validatePayload(manifest, mode, bytes);
    payloads.set(spec.path, bytes);
  }
  return { folder: "", manifest, release, get: name => payloads.get(name) };
}
