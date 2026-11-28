#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
import argparse
import json
import shlex
import subprocess
import sys
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description="Merge IDF flash segments without full-flash padding")
    parser.add_argument("--build-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    build_dir = args.build_dir.resolve()
    tokens = shlex.split((build_dir / "flash_args").read_text(encoding="utf-8"))
    parameters = {}
    segments = []
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if token in {"--flash-mode", "--flash-freq", "--flash-size"}:
            if index + 1 >= len(tokens):
                parser.error(f"missing value for {token}")
            parameters[token] = tokens[index + 1]
            index += 2
            continue
        if token.startswith("0x") and index + 1 < len(tokens):
            try:
                int(token, 16)
            except ValueError:
                index += 1
                continue
            filename = (build_dir / tokens[index + 1]).resolve()
            if not filename.is_relative_to(build_dir):
                parser.error("flash segment is outside the IDF build directory")
            segments.extend((token, str(filename)))
            index += 2
            continue
        index += 1

    if not segments or set(parameters) != {"--flash-mode", "--flash-freq", "--flash-size"}:
        parser.error("IDF flash_args is missing flash settings or image segments")

    chip = json.loads((build_dir / "project_description.json").read_text(encoding="utf-8"))["target"]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    command = [
        sys.executable,
        "-m",
        "esptool",
        "--chip",
        chip,
        "merge-bin",
        "--output",
        str(args.output.resolve()),
        "--format",
        "raw",
        "--flash-mode",
        parameters["--flash-mode"],
        "--flash-freq",
        parameters["--flash-freq"],
        "--flash-size",
        parameters["--flash-size"],
        *segments,
    ]
    subprocess.run(command, check=True)


if __name__ == "__main__":
    main()
