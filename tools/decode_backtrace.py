#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Decode ESP32 backtraces in a raw UART capture using its matching ELF in SBX."""

import argparse
import re
import subprocess
from pathlib import Path


BACKTRACE = re.compile(rb"Backtrace:\s*((?:0x[0-9a-fA-F]+:0x[0-9a-fA-F]+\s*)+)")
FRAME = re.compile(rb"(0x[0-9a-fA-F]+):0x[0-9a-fA-F]+")


def addresses(capture: bytes) -> list[str]:
    return [
        match.group(1).decode("ascii")
        for trace in BACKTRACE.finditer(capture)
        for match in FRAME.finditer(trace.group(1))
    ]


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
            ["xtensa-esp32s3-elf-addr2line", "-a", "-f", "-C", "-e", str(args.elf), *frames],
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
