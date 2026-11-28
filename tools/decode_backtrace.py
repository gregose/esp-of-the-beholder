#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Decode ESP32 backtraces in a raw UART capture using its matching ELF in SBX."""

import argparse
import re
import subprocess
from pathlib import Path


BACKTRACE = re.compile(rb"Backtrace:\s*((?:0x[0-9a-fA-F]+:0x[0-9a-fA-F]+\s*)+)")
FRAME = re.compile(rb"(0x[0-9a-fA-F]+):0x[0-9a-fA-F]+")
# RISC-V (ESP32-P4) panics dump registers instead of an unwound backtrace.
RISCV_REGISTER = re.compile(rb"\b(?:MEPC|RA)\s*:\s*(0x[0-9a-fA-F]+)")
ADDR2LINE = {94: "xtensa-esp32s3-elf-addr2line", 243: "riscv32-esp-elf-addr2line"}


def addresses(capture: bytes) -> list[str]:
    found = []
    for trace in BACKTRACE.finditer(capture):
        found.extend((trace.start(), match.group(1)) for match in FRAME.finditer(trace.group(1)))
    found.extend((match.start(), match.group(1)) for match in RISCV_REGISTER.finditer(capture))
    return [address.decode("ascii") for _, address in sorted(found, key=lambda item: item[0])]


def addr2line(elf: Path) -> str:
    header = elf.read_bytes()[:20]
    if header[:4] != b"\x7fELF" or len(header) < 20:
        raise ValueError(f"not an ELF file: {elf}")
    machine = int.from_bytes(header[18:20], "little")
    if machine not in ADDR2LINE:
        raise ValueError(f"unsupported ELF machine {machine}")
    return ADDR2LINE[machine]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("elf", type=Path, help="ELF from the captured firmware, not a later build")
    parser.add_argument("--output", type=Path, required=True, help="decoded text file (overwritten)")
    args = parser.parse_args()
    if not args.elf.is_file():
        parser.error(f"ELF not found: {args.elf}")
    frames = addresses(args.capture.read_bytes())
    if frames:
        result = subprocess.run(
            [addr2line(args.elf), "-a", "-f", "-C", "-e", str(args.elf), *frames],
            check=True,
            text=True,
            capture_output=True,
        )
        text = result.stdout
    else:
        text = "No Backtrace frames found.\n"
    args.output.write_text(text, encoding="utf-8")
    print(f"Decoded {len(frames)} frames to {args.output}")


if __name__ == "__main__":
    main()
