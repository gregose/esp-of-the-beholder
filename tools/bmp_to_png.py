#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Convert existing project-generated screenshot BMPs using the shared PNG writer."""
import argparse
import struct
from pathlib import Path

from .serial_protocol import MAX_HEIGHT, MAX_WIDTH, screenshot_png


def bmp_to_rgb565(bitmap: bytes) -> tuple[int, int, bytes]:
    """Recover the exact RGB565 pixels from a project-generated screenshot BMP."""
    if len(bitmap) < 54 or bitmap[:2] != b"BM":
        raise ValueError("not a complete BMP header")
    file_size, reserved1, reserved2, offset = struct.unpack_from("<IHHI", bitmap, 2)
    header, width, height, planes, depth, compression, image_size = (
        struct.unpack_from("<IiiHHII", bitmap, 14)
    )
    if (
        header != 40
        or not 0 < width <= MAX_WIDTH
        or not 0 < height <= MAX_HEIGHT
        or planes != 1
        or depth != 24
        or compression != 0
        or offset != 54
        or reserved1 != 0
        or reserved2 != 0
        or struct.unpack_from("<II", bitmap, 46) != (0, 0)
    ):
        raise ValueError("expected a project bottom-up 24-bit BI_RGB screenshot BMP")
    stride = (width * 3 + 3) & ~3
    expected_size = stride * height
    if image_size != expected_size or file_size != 54 + expected_size or len(bitmap) != file_size:
        raise ValueError("BMP size does not match dimensions")

    # Invert the project's rounded RGB565 expansion, rejecting non-project colors.
    levels5 = {(value * 255 + 15) // 31: value for value in range(32)}
    levels6 = {(value * 255 + 31) // 63: value for value in range(64)}
    pixels = bytearray()
    for y in range(height - 1, -1, -1):
        row = bitmap[54 + y * stride : 54 + y * stride + width * 3]
        for blue, green, red in struct.iter_unpack("BBB", row):
            try:
                pixel = (levels5[red] << 11) | (levels6[green] << 5) | levels5[blue]
            except KeyError as error:
                raise ValueError("BMP contains colors not produced by project RGB565 expansion") from error
            pixels.extend(struct.pack("<H", pixel))
    return width, height, bytes(pixels)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bitmap", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.bitmap.resolve() == args.output.resolve():
        parser.error("input and output must be different paths")
    try:
        width, height, pixels = bmp_to_rgb565(args.bitmap.read_bytes())
        args.output.write_bytes(screenshot_png(width, height, pixels))
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(f"Wrote {width}x{height} PNG: {args.output}")


if __name__ == "__main__":
    main()
