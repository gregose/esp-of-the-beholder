#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
import argparse
from pathlib import Path

from .serial_protocol import ProtocolError, decode_capture


def main() -> None:
    parser = argparse.ArgumentParser(description="Decode a raw serial screenshot capture to BMP")
    parser.add_argument("capture", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        width, height = decode_capture(args.capture, args.output)
    except ProtocolError as error:
        parser.error(str(error))
    print(f"Wrote {width}x{height} BMP: {args.output}")


if __name__ == "__main__":
    main()
