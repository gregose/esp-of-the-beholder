# SPDX-License-Identifier: GPL-3.0-or-later
"""Check tools/boot_assets.py (#71): PNG decoding and validation against the
docs/boot-ux.md asset spec, the generated C (compiled on the host) and the
committed placeholder PNGs."""

import shutil
import struct
import subprocess
import tempfile
import unittest
import zlib
from pathlib import Path

from tools import boot_assets

ROOT = Path(__file__).resolve().parents[1]
FONT = ROOT / "third_party/scummvm/graphics/fonts/consolefont.cpp"


def chunk(kind, body):
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))


def encode_png(width, height, rows, color=2, filters=(0,), interlace=0, extra=b""):
    """Encode RGB(A) rows, cycling through the given PNG filter types."""
    channels = 4 if color == 6 else 3
    raw = bytearray()
    previous = bytes(width * channels)
    for y, row in enumerate(rows):
        line = bytes(v for px in row for v in px)
        kind = filters[y % len(filters)]
        out = bytearray()
        for i, value in enumerate(line):
            a = line[i - channels] if i >= channels else 0
            b = previous[i]
            c = previous[i - channels] if i >= channels else 0
            predictor = {0: 0, 1: a, 2: b, 3: (a + b) >> 1, 4: boot_assets._paeth(a, b, c)}[kind]
            out.append((value - predictor) & 255)
        raw += bytes([kind]) + out
        previous = line
    return (boot_assets.PNG_SIGNATURE
            + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, color, 0, 0, interlace))
            + extra + chunk(b"IDAT", zlib.compress(bytes(raw))) + chunk(b"IEND", b""))


class BootAssetTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = Path(self.dir.name)

    def tearDown(self):
        self.dir.cleanup()

    def write(self, name, data):
        path = self.path / name
        path.write_bytes(data)
        return path

    def test_rgb_filters_decode_exactly(self):
        rows = [[((x * 37 + y * 11) & 255, (x * y) & 255, (200 - x) & 255) for x in range(7)]
                for y in range(10)]
        path = self.write("f.png", encode_png(7, 10, rows, filters=(0, 1, 2, 3, 4)))
        self.assertEqual(boot_assets.read_png(path), (7, 10, rows))

    def test_indexed_round_trip_and_rgb565_palette(self):
        palette = [(0, 0, 0), (255, 255, 255), (240, 224, 176)]
        indices = [0, 1, 2, 1, 0, 2]
        path = self.path / "i.png"
        boot_assets.write_indexed_png(path, 3, 2, palette, indices)
        _, _, rows = boot_assets.read_png(path)
        self.assertEqual([px for row in rows for px in row], [palette[i] for i in indices])
        rgb_palette, pixels = boot_assets.index_image(path, (3, 2))
        self.assertEqual(rgb_palette, [0x0000, 0xFFFF, 0xF716])
        self.assertEqual(list(pixels), indices)

    def test_spec_violations_are_rejected(self):
        opaque = [[(1, 2, 3)] * 4] * 4
        cases = {
            "size": (encode_png(4, 4, opaque), (5, 4)),
            "interlace": (encode_png(4, 4, opaque, interlace=1), (4, 4)),
            "alpha": (encode_png(4, 4, [[(1, 2, 3, 128)] * 4] * 4, color=6), (4, 4)),
            "trns": (encode_png(4, 4, opaque, extra=chunk(b"tRNS", b"\x00\x00\x00\x00\x00\x00")),
                     (4, 4)),
        }
        for name, (data, size) in cases.items():
            with self.subTest(name), self.assertRaises(boot_assets.AssetError):
                boot_assets.index_image(self.write(name + ".png", data), size)
        many = [[(x << 3, y << 2, 0) for x in range(32)] for y in range(16)]
        with self.assertRaisesRegex(boot_assets.AssetError, "256"):
            boot_assets.index_image(self.write("many.png", encode_png(32, 16, many)), (32, 16))

    def test_rgba_opaque_is_accepted(self):
        rows = [[(9, 8, 7, 255)] * 2] * 2
        palette, pixels = boot_assets.index_image(self.write("a.png", encode_png(2, 2, rows, 6)),
                                                  (2, 2))
        self.assertEqual(len(palette), 1)
        self.assertEqual(pixels, bytes(4))

    def test_console_font_glyphs(self):
        glyphs = boot_assets.parse_console_font(FONT)
        self.assertEqual(len(glyphs), 95)
        self.assertEqual(glyphs[0], [0] * 8)
        self.assertEqual(glyphs[ord("!") - 32][1], 0x20)
        self.assertTrue(all(row & 0x07 == 0 for glyph in glyphs for row in glyph))

    def test_committed_assets_generate_compilable_c(self):
        source = boot_assets.generate_c(ROOT / "assets/boot", FONT)
        self.assertIn('{"eob", &boot_image_tile_eob}', source)
        self.assertIn('{"eob2", &boot_image_tile_eob2}', source)
        self.assertIn("const size_t boot_tile_count = 2;", source)
        out = self.path / "gen.c"
        out.write_text(source)
        subprocess.run([shutil.which("cc") or "cc", "-std=c11", "-Wall", "-Wextra", "-Werror",
                        "-I", str(ROOT / "main"), "-c", str(out), "-o", str(self.path / "gen.o")],
                       check=True)

    def test_tile_names_are_game_ids_and_assets_are_required(self):
        boot_assets.placeholders(self.path, FONT)
        self.assertEqual(sorted(boot_assets.discover_assets(self.path)),
                         ["selector", "splash", "tile_eob", "tile_eob2"])
        (self.path / "tile-Bad.png").write_bytes(b"")
        with self.assertRaises(boot_assets.AssetError):
            boot_assets.discover_assets(self.path)
        (self.path / "tile-Bad.png").unlink()
        (self.path / "splash.png").unlink()
        with self.assertRaisesRegex(boot_assets.AssetError, "splash"):
            boot_assets.discover_assets(self.path)


if __name__ == "__main__":
    unittest.main()
