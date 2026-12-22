// SPDX-License-Identifier: GPL-3.0-or-later
import { ESPError } from "esptool-js";

// Only these transport.read() errors from the pinned loader permit a lower rate.
export function linkFailure(error) {
  for (let cause = error; cause; cause = cause.cause) {
    if (!(cause instanceof ESPError)) continue;
    const head = /^Invalid head of packet \(0x([\da-f]{1,2})\): Possible serial noise or corruption\.$/.exec(cause.message);
    if (head) return head[1] === "0" ? "invalid packet head (0x0)" : "invalid packet head";
    if (/^Invalid SLIP escape \(0xdb, 0x[\da-f]{1,2}\)$/.test(cause.message)) return "invalid SLIP escape";
    if (cause.message === "Serial data stream stopped: Possible serial noise or corruption.") return "timeout before packet";
    if (cause.message === "No serial data received.") return "timeout within packet";
    break;
  }
}

// The loader can include received data in exceptions. Never copy error text or
// use its raw debug log, even when the user has explicitly requested a trace.
function reason(error) {
  const link = linkFailure(error);
  if (link) return link;
  for (let cause = error; cause; cause = cause.cause) {
    if (["NetworkError", "NotSupportedError", "SecurityError", "NotAllowedError", "NotFoundError",
      "InvalidStateError", "AbortError", "FramingError", "BufferOverrunError", "ParityError", "BreakError"].includes(cause.name)) {
      return cause.name;
    }
    const text = cause.message || "";
    if (/^P4 security check blocked/.test(text)) return "security check blocked";
    if (/^(Wrong chip|Unexpected chip ID|P4 security response has no matching)/.test(text)) return "wrong chip or ROM mode";
    if (/^Device identity changed/.test(text)) return "identity changed";
    if (/^This build needs ESP32-P4/.test(text)) return "unsupported revision";
    if (/^Use the upper USB-C/.test(text)) return "wrong USB interface";
    if (/^Failed to start stub/.test(text)) return "unexpected stub greeting";
    if (/^SPI probe failed/.test(text)) return "invalid flash ID";
    if (/^SPI IDs disagree/.test(text)) return "inconsistent flash IDs";
    if (/^(Detected .* flash|Unknown flash capacity|Unsupported flash type)/.test(text)) return "unsupported flash capacity";
    if (/^Partition table differs/.test(text)) return "layout mismatch";
    if (/^On-board checksum differs/.test(text)) return "checksum mismatch";
    if (/^Failed to .* failed with status/.test(text)) return "command rejected";
    if (/^Failed to .*Only got /s.test(text)) return "short reply";
    if (/^Failed to connect with the device/.test(text)) return "SYNC exhausted";
    if (/^Guru Meditation Error/.test(text)) return "device panic";
    if (/^(invalid response|Invalid .*response|Invalid .*checksum)/.test(text)) return "invalid reply";
  }
  return "failed";
}

export class SerialTrace {
  lines = [];

  begin(rate) {
    this.rom = this.rate = rate;
    this.started = performance.now();
    this.resets = this.syncs = this.rxErrors = 0;
    this.boot = null;
    this.misses = new Map();
    this.times = new Map();
  }

  stage(name) {
    const now = performance.now();
    if (this.current) {
      const total = this.times.get(this.current) || 0;
      this.times.set(this.current, total + now - this.since);
    }
    this.current = name;
    this.since = now;
  }

  missedSync(error) {
    const detail = `${reason(error)} after ${this.replies}/8 replies`;
    this.misses.set(detail, (this.misses.get(detail) || 0) + 1);
  }

  finish(configured, error) {
    const last = this.current;
    this.stage(null);
    const ms = Math.round(this.since - this.started);
    const timings = Array.from(this.times, ([name, time]) => `${name} ${Math.round(time)}`).join(", ");
    const counts = `resets ${this.resets}, SYNC ${this.syncs}`;
    const misses = Array.from(this.misses, ([detail, n]) => `${n}x ${detail}`);
    if (misses.length > 3) misses.splice(2, misses.length - 3, "…");
    if (this.rxErrors) misses.push(`serial read errors ${this.rxErrors}`);
    if (this.boot) misses.push(this.boot);
    const result = error ? `${last}: ${reason(error)}` : "link OK";
    this.identified = !error;
    if (this.lines.length) this.lines.push("");
    this.lines.push(`ROM ${this.rom} | Requested ${this.rate}, configured ${configured || "none"} | ${ms} ms | ${result}`,
      `  ${counts}${misses.length ? "; " + misses.join("; ") : ""}`, `  ms: ${timings}`);
  }

  failure(stage, error) {
    const elapsed = stage === "Write" ? ` after ${Math.round(performance.now() - this.writeStarted)} ms` : "";
    this.lines.push(`${stage}${elapsed}: ${reason(error)}`);
  }

  startWrite() {
    this.writeStarted = performance.now();
    this.transferLine = this.lines.length;
    this.lines.push("Transfer: no blocks acknowledged");
  }

  transfer(done, total, elapsed, speed) {
    this.lines[this.transferLine] = `Transfer: ${done}/${total} compressed bytes acknowledged in ${Math.round(elapsed)} ms` +
      (done && elapsed > 0 ? `, ${speed}` : "");
  }
}
