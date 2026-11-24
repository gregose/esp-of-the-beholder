# SPDX-License-Identifier: GPL-3.0-or-later
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

from tools.bmp_to_png import bmp_to_rgb565
from tools.serial_protocol import screenshot_bmp, screenshot_png


class BmpToPngTests(unittest.TestCase):
    pixels = struct.pack("<6H", 0xF800, 0x07E0, 0x001F, 0xFFFF, 0, 0x8410)

    def run_cli(self, source, output):
        return subprocess.run(
            [sys.executable, "-m", "tools.bmp_to_png", str(source), str(output)],
            capture_output=True, text=True, check=False,
        )

    def test_cli_preserves_odd_width_padding_colors_and_row_order(self):
        bitmap = screenshot_bmp(3, 2, self.pixels)
        self.assertEqual(bmp_to_rgb565(bitmap), (3, 2, self.pixels))
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / "screen.bmp"
            output = source.with_suffix(".png")
            source.write_bytes(bitmap)
            result = self.run_cli(source, output)
            self.assertEqual(result.returncode, 0, result.stderr)
            png = output.read_bytes()
            self.assertEqual(png, screenshot_png(3, 2, self.pixels))
            self.assertEqual(png[:8], b"\x89PNG\r\n\x1a\n")
            offset = 8
            chunks = []
            while offset < len(png):
                size = struct.unpack_from(">I", png, offset)[0]
                name = png[offset + 4 : offset + 8]
                data = png[offset + 8 : offset + 8 + size]
                crc = struct.unpack_from(">I", png, offset + 8 + size)[0]
                self.assertEqual(crc, zlib.crc32(name + data))
                chunks.append((name, data))
                offset += size + 12
            self.assertEqual(offset, len(png))
            self.assertEqual([name for name, _ in chunks], [b"IHDR", b"IDAT", b"IEND"])
            self.assertEqual(
                struct.unpack(">IIBBBBB", chunks[0][1]), (3, 2, 8, 2, 0, 0, 0)
            )
            self.assertEqual(
                zlib.decompress(chunks[1][1]),
                b"\0\xff\0\0\0\xff\0\0\0\xff"
                b"\0\xff\xff\xff\0\0\0\x84\x82\x84",
            )
            self.assertEqual(chunks[2][1], b"")
            self.assertEqual(source.read_bytes(), bitmap)
            result = self.run_cli(source, source)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(source.read_bytes(), bitmap)

    def test_all_rgb565_colors_round_trip_exactly(self):
        pixels = struct.pack("<65536H", *range(65536))
        self.assertEqual(
            bmp_to_rgb565(screenshot_bmp(256, 256, pixels)), (256, 256, pixels)
        )

    def test_invalid_inputs_are_rejected_without_new_output(self):
        bitmap = screenshot_bmp(3, 2, self.pixels)
        invalid = [b"", bitmap[:53], bitmap[:-1], bitmap + b"\0"]
        for offset, fmt, value in (
            (0, "2s", b"NO"), (2, "I", 0), (6, "H", 1), (10, "I", 55),
            (14, "I", 108), (18, "i", 0), (22, "i", -2), (26, "H", 2),
            (28, "H", 32), (30, "I", 1), (34, "I", 0), (46, "I", 1),
            (18, "i", 801), (22, "i", 481), (54, "B", 1),
        ):
            data = bytearray(bitmap)
            struct.pack_into("<" + fmt, data, offset, value)
            invalid.append(bytes(data))
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / "bad.bmp"
            output = source.with_suffix(".png")
            for data in invalid:
                with self.subTest(data=data[:55]):
                    with self.assertRaises(ValueError):
                        bmp_to_rgb565(data)
                    source.write_bytes(data)
                    result = self.run_cli(source, output)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("error:", result.stderr)
                    self.assertFalse(output.exists())
            output.write_bytes(b"older artifact")
            result = self.run_cli(source, output)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(output.read_bytes(), b"older artifact")


if __name__ == "__main__":
    unittest.main()
