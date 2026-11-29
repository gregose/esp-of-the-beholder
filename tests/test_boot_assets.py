# SPDX-License-Identifier: GPL-3.0-or-later
"""Check tools/boot_assets.py (#71): PNG decoding and validation against the
docs/boot-ux.md asset spec, the generated C (compiled on the host) and the
committed placeholder PNGs."""

import shutil
import re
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


def encode_png(width, height, rows, color=3, filters=(0,), interlace=0, extra=b"",
               palette=None):
    """Encode rows of 8-bit samples, cycling through the given PNG filter types.

    Colour type 3 rows hold palette indices (ints); types 2/6 hold RGB(A) tuples.
    """
    channels = {2: 3, 3: 1, 6: 4}[color]
    if color == 3:
        rows = [[(v,) for v in row] for row in rows]
        if palette is None:
            palette = [(i, i, i) for i in range(256)]
        extra = chunk(b"PLTE", b"".join(bytes(c) for c in palette)) + extra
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

    def test_indexed_filters_decode_exactly(self):
        palette = [(i, 255 - i, (i * 7) & 255) for i in range(256)]
        rows = [[(x * 37 + y * 11) & 255 for x in range(7)] for y in range(10)]
        path = self.write("f.png", encode_png(7, 10, rows, filters=(0, 1, 2, 3, 4),
                                              palette=palette))
        self.assertEqual(boot_assets.read_png(path),
                         (7, 10, [[palette[i] for i in row] for row in rows]))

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
        indexed = [[1] * 4] * 4
        cases = {
            "size": (encode_png(4, 4, indexed), (5, 4)),
            "interlace": (encode_png(4, 4, indexed, interlace=1), (4, 4)),
            "rgb": (encode_png(4, 4, [[(1, 2, 3)] * 4] * 4, color=2), (4, 4)),
            "rgba": (encode_png(4, 4, [[(1, 2, 3, 255)] * 4] * 4, color=6), (4, 4)),
            "trns": (encode_png(4, 4, indexed, extra=chunk(b"tRNS", b"\xff\x80")), (4, 4)),
            "index": (encode_png(4, 4, indexed, palette=[(0, 0, 0)]), (4, 4)),
            "palette": (encode_png(4, 4, indexed, palette=[(0, 0, 0)] * 257), (4, 4)),
        }
        for name, (data, size) in cases.items():
            with self.subTest(name), self.assertRaises(boot_assets.AssetError):
                boot_assets.index_image(self.write(name + ".png", data), size)

    def test_opaque_trns_is_accepted(self):
        data = encode_png(2, 2, [[0, 1]] * 2, palette=[(9, 8, 7), (1, 2, 3)],
                          extra=chunk(b"tRNS", b"\xff\xff"))
        palette, pixels = boot_assets.index_image(self.write("a.png", data), (2, 2))
        self.assertEqual(len(palette), 2)
        self.assertEqual(pixels, bytes([0, 1, 0, 1]))

    def test_console_font_glyphs(self):
        glyphs = boot_assets.parse_console_font(FONT)
        self.assertEqual(len(glyphs), 95)
        self.assertEqual(glyphs[0], [0] * 8)
        self.assertEqual(glyphs[ord("!") - 32][1], 0x20)
        self.assertTrue(all(row & 0x07 == 0 for glyph in glyphs for row in glyph))

    def test_boot_period_is_a_baseline_dot_and_other_glyphs_are_unchanged(self):
        glyphs = boot_assets.parse_console_font(FONT)
        source = FONT.read_text(encoding="latin-1")
        for match in re.finditer(r"static const byte glyph(\d+)\[\] = \{([^}]*)\}", source):
            code = int(match.group(1))
            if not 32 <= code <= 126:
                continue
            original = [int(v, 16) for v in re.findall(r"0x[0-9A-Fa-f]{2}", match.group(2))]
            with self.subTest(character=chr(code)):
                if code == ord("."):
                    self.assertEqual(glyphs[code - 32], [0, 0, 0, 0, 0, 0, 0x20, 0])
                    self.assertNotEqual(glyphs[code - 32], original)
                else:
                    self.assertEqual(glyphs[code - 32], original)

    def test_committed_assets_generate_compilable_c(self):
        source = boot_assets.generate_c(ROOT / "assets/boot", FONT)
        self.assertIn("{0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x20, 0x00}, /* 46 */", source)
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
