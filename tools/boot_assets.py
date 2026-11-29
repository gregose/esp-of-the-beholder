# SPDX-License-Identifier: GPL-3.0-or-later
"""Boot splash and game selector artwork tooling (#71).

``generate-c`` converts the committed boot PNGs (``assets/boot``) and the
public-domain 5x8 console font vendored with ScummVM into one C file of
indexed pixels plus RGB565 palettes. The build runs it, so swapping art only
means replacing PNGs. ``placeholders`` writes programmatic placeholder PNGs
(for pipeline tests or new games; the committed art in assets/boot is final). Pure Python (zlib only) so it runs in SBX without Pillow.

See docs/boot-ux.md for the asset spec these checks enforce.
"""

import argparse
import re
import struct
import sys
import zlib
from pathlib import Path

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
FIRST_CHAR, LAST_CHAR = 32, 126
FONT_W, FONT_H = 5, 8
SCREEN_SIZE = (320, 200)
TILE_SIZE = (120, 150)
# Mirrors the selector slots in main/boot_ui.h (docs/boot-ux.md).
SLOT_X = (28, 172)
SLOT_Y = 31


class AssetError(ValueError):
    pass


def _paeth(a, b, c):
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    return b if pb <= pc else c


def read_png(path):
    """Decode an indexed PNG into (width, height, rows of (r, g, b) tuples)."""
    data = Path(path).read_bytes()
    if not data.startswith(PNG_SIGNATURE):
        raise AssetError(f"{path}: not a PNG")
    pos = len(PNG_SIGNATURE)
    header = None
    palette = None
    idat = bytearray()
    while pos + 8 <= len(data):
        length, kind = struct.unpack(">I4s", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + length]
        if len(body) != length:
            raise AssetError(f"{path}: truncated {kind!r} chunk")
        pos += 12 + length
        if kind == b"IHDR":
            header = struct.unpack(">IIBBBBB", body)
        elif kind == b"PLTE":
            if not body or len(body) % 3 or len(body) > 256 * 3:
                raise AssetError(f"{path}: palette must have 1-256 RGB entries")
            palette = [tuple(body[i:i + 3]) for i in range(0, len(body), 3)]
        elif kind == b"tRNS":
            if any(b != 255 for b in body):
                raise AssetError(f"{path}: transparency is not supported")
        elif kind == b"IDAT":
            idat += body
        elif kind == b"IEND":
            break
    if header is None:
        raise AssetError(f"{path}: missing IHDR")
    width, height, depth, color, _, _, interlace = header
    if interlace:
        raise AssetError(f"{path}: interlaced PNGs are not supported")
    if color != 3:
        raise AssetError(f"{path}: must be an indexed PNG (colour type 3), got type {color}")
    if depth not in (1, 2, 4, 8):
        raise AssetError(f"{path}: unsupported bit depth {depth}")
    if not palette:
        raise AssetError(f"{path}: indexed PNG without a palette")
    raw = zlib.decompress(bytes(idat))
    stride = (width * depth + 7) // 8
    bpp = 1
    if len(raw) != height * (stride + 1):
        raise AssetError(f"{path}: image data size mismatch")
    rows = []
    previous = bytearray(stride)
    for y in range(height):
        start = y * (stride + 1)
        kind = raw[start]
        line = bytearray(raw[start + 1:start + 1 + stride])
        for i in range(stride):
            a = line[i - bpp] if i >= bpp else 0
            b = previous[i]
            c = previous[i - bpp] if i >= bpp else 0
            if kind == 1:
                line[i] = (line[i] + a) & 255
            elif kind == 2:
                line[i] = (line[i] + b) & 255
            elif kind == 3:
                line[i] = (line[i] + ((a + b) >> 1)) & 255
            elif kind == 4:
                line[i] = (line[i] + _paeth(a, b, c)) & 255
            elif kind:
                raise AssetError(f"{path}: bad filter {kind}")
        previous = line
        row = []
        per_byte = 8 // depth
        mask = (1 << depth) - 1
        for x in range(width):
            byte = line[x // per_byte]
            index = (byte >> (8 - depth * (x % per_byte + 1))) & mask
            if index >= len(palette):
                raise AssetError(f"{path}: palette index {index} out of range")
            row.append(palette[index])
        rows.append(row)
    return width, height, rows


def _chunk(kind, body):
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))


def write_indexed_png(path, width, height, palette, indices):
    """Write 8-bit indexed pixels (row-major list) with an RGB palette."""
    if len(palette) > 256 or len(indices) != width * height:
        raise AssetError("invalid indexed image")
    raw = b"".join(b"\x00" + bytes(indices[y * width:(y + 1) * width]) for y in range(height))
    png = (PNG_SIGNATURE
           + _chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 3, 0, 0, 0))
           + _chunk(b"PLTE", b"".join(bytes(c) for c in palette))
           + _chunk(b"IDAT", zlib.compress(raw, 9))
           + _chunk(b"IEND", b""))
    Path(path).write_bytes(png)


def rgb565(color):
    r, g, b = color
    return (r >> 3) << 11 | (g >> 2) << 5 | b >> 3


def index_image(path, size):
    """Validate a boot asset and return (RGB565 palette, index bytes)."""
    width, height, rows = read_png(path)
    if (width, height) != size:
        raise AssetError(f"{path}: expected {size[0]}x{size[1]}, got {width}x{height}")
    lookup = {}
    palette = []
    indices = bytearray()
    for row in rows:
        for color in row:
            value = rgb565(color)
            index = lookup.get(value)
            if index is None:
                if len(palette) == 256:
                    raise AssetError(f"{path}: more than 256 colours")
                index = lookup[value] = len(palette)
                palette.append(value)
            indices.append(index)
    return palette, bytes(indices)


def parse_console_font(path):
    """Boot glyph rows for ASCII 32..126, with a baseline dot for '.'."""
    text = Path(path).read_text(encoding="latin-1")
    if "Public domain font" not in text:
        raise AssetError(f"{path}: expected the public-domain Misc-Fixed console font")
    glyphs = {}
    for match in re.finditer(r"static const byte glyph(\d+)\[\] = \{([^}]*)\}", text):
        code = int(match.group(1))
        values = [int(v, 16) for v in re.findall(r"0x[0-9A-Fa-f]{2}", match.group(2))]
        if FIRST_CHAR <= code <= LAST_CHAR:
            if len(values) != FONT_H:
                raise AssetError(f"{path}: glyph {code} has {len(values)} rows")
            glyphs[code] = values
    missing = [c for c in range(FIRST_CHAR, LAST_CHAR + 1) if c not in glyphs]
    if missing:
        raise AssetError(f"{path}: missing glyphs {missing[:5]}")
    # The console font's period is a cross; boot text uses a single baseline dot.
    glyphs[ord(".")] = [0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x20, 0x00]
    return [glyphs[c] for c in range(FIRST_CHAR, LAST_CHAR + 1)]


def discover_assets(asset_dir):
    """Map C symbol suffix -> (path, size, game id or None)."""
    asset_dir = Path(asset_dir)
    assets = {
        "splash": (asset_dir / "splash.png", SCREEN_SIZE, None),
        "selector": (asset_dir / "selector.png", SCREEN_SIZE, None),
    }
    for tile in sorted(asset_dir.glob("tile-*.png")):
        game = tile.stem[len("tile-"):]
        if not re.fullmatch(r"[a-z0-9]{1,15}", game):
            raise AssetError(f"{tile}: tile names are tile-<scummvm game id>.png")
        assets["tile_" + game] = (tile, TILE_SIZE, game)
    for name, (path, _, _) in assets.items():
        if not path.is_file():
            raise AssetError(f"missing boot asset {path}")
    return assets


def _c_array(values, per_line, fmt):
    lines = []
    for i in range(0, len(values), per_line):
        lines.append("    " + ", ".join(fmt.format(v) for v in values[i:i + per_line]) + ",")
    return "\n".join(lines)


def generate_c(asset_dir, font_path):
    assets = discover_assets(asset_dir)
    font = parse_console_font(font_path)
    out = [
        "// Generated by tools/boot_assets.py from assets/boot and the public-domain",
        "// Misc-Fixed 5x8 console font (third_party/scummvm/graphics/fonts/consolefont.cpp,",
        "// \"Public domain font.  Share and enjoy.\"). Do not edit.",
        "// Boot-only period override: baseline dot; all other glyphs unchanged.",
        '#include "boot_assets.h"',
        "",
        "const uint8_t boot_font_glyphs[BOOT_FONT_LAST - BOOT_FONT_FIRST + 1][BOOT_FONT_H] = {",
    ]
    for code, rows in zip(range(FIRST_CHAR, LAST_CHAR + 1), font):
        out.append("    {" + ", ".join(f"0x{v:02x}" for v in rows) + f"}}, /* {code} */")
    out.append("};")
    tiles = []
    for name, (path, size, game) in assets.items():
        palette, indices = index_image(path, size)
        out += [
            "",
            f"static const uint16_t {name}_palette[{len(palette)}] = {{",
            _c_array(palette, 12, "0x{:04x}"),
            "};",
            f"static const uint8_t {name}_pixels[{len(indices)}] = {{",
            _c_array(list(indices), 24, "{}"),
            "};",
            f"const boot_image_t boot_image_{name} = "
            f"{{{size[0]}, {size[1]}, {len(palette)}, {name}_palette, {name}_pixels}};",
        ]
        if game:
            tiles.append((game, name))
    out += ["", "const boot_tile_t boot_tiles[] = {"]
    out += [f'    {{"{game}", &boot_image_{name}}},' for game, name in tiles]
    if not tiles:
        out.append("    {0, 0},")
    out += ["};", f"const size_t boot_tile_count = {len(tiles)};", ""]
    return "\n".join(out)


class Canvas:
    """Indexed drawing surface for the placeholder art."""

    def __init__(self, width, height, palette, background=0):
        self.width, self.height = width, height
        self.palette = list(palette)
        self.pixels = [background] * (width * height)

    def rect(self, x, y, w, h, color):
        for yy in range(max(0, y), min(self.height, y + h)):
            for xx in range(max(0, x), min(self.width, x + w)):
                self.pixels[yy * self.width + xx] = color

    def frame(self, x, y, w, h, color, thickness=1):
        self.rect(x, y, w, thickness, color)
        self.rect(x, y + h - thickness, w, thickness, color)
        self.rect(x, y, thickness, h, color)
        self.rect(x + w - thickness, y, thickness, h, color)

    def text(self, font, s, y, color, scale=1, x=None, shadow=None):
        width = len(s) * FONT_W * scale
        if x is None:
            x = (self.width - width) // 2
        if shadow is not None:
            self.text(font, s, y + scale, shadow, scale, x + scale)
        for i, ch in enumerate(s):
            code = ord(ch)
            rows = font[code - FIRST_CHAR] if FIRST_CHAR <= code <= LAST_CHAR else font[0]
            for gy, bits in enumerate(rows):
                for gx in range(FONT_W):
                    if bits & (0x80 >> gx):
                        self.rect(x + (i * FONT_W + gx) * scale, y + gy * scale, scale, scale, color)

    def save(self, path):
        write_indexed_png(path, self.width, self.height, self.palette, self.pixels)


# Placeholder palette: 0 black, 1 parchment, 2 gold, 3 dark stone, 4 stone,
# 5 deep red, 6 deep blue, 7 dim parchment.
PLACEHOLDER_PALETTE = [(0, 0, 0), (240, 224, 176), (224, 176, 64), (24, 28, 36),
                       (64, 64, 72), (104, 24, 24), (24, 40, 104), (160, 144, 128)]


def placeholders(out_dir, font_path):
    font = parse_console_font(font_path)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    splash = Canvas(*SCREEN_SIZE, PLACEHOLDER_PALETTE, 3)
    splash.frame(6, 6, 308, 152, 2, 2)
    splash.text(font, "ESP OF THE", 30, 1, 3, shadow=0)
    splash.text(font, "BEHOLDER", 64, 2, 6, shadow=0)
    splash.text(font, "PLACEHOLDER ART", 130, 7)
    splash.rect(0, 164, 320, 36, 0)
    splash.save(out / "splash.png")

    selector = Canvas(*SCREEN_SIZE, PLACEHOLDER_PALETTE, 3)
    selector.text(font, "CHOOSE YOUR QUEST", 5, 2, 2, shadow=0)
    for x in SLOT_X:
        selector.rect(x - 4, SLOT_Y - 4, TILE_SIZE[0] + 8, TILE_SIZE[1] + 8, 4)
    selector.rect(0, 186, 320, 14, 0)
    selector.save(out / "selector.png")

    tiles = {"eob": (5, ["EYE OF THE", "BEHOLDER"], "I", None),
             "eob2": (6, ["EYE OF THE", "BEHOLDER"], "II", "LEGEND OF DARKMOON")}
    for game, (color, lines, numeral, subtitle) in tiles.items():
        tile = Canvas(*TILE_SIZE, PLACEHOLDER_PALETTE, color)
        tile.frame(0, 0, TILE_SIZE[0], TILE_SIZE[1], 2, 2)
        tile.frame(6, 6, TILE_SIZE[0] - 12, TILE_SIZE[1] - 12, 7)
        tile.text(font, lines[0], 16, 1, 2, shadow=0)
        tile.text(font, lines[1], 36, 2, 2, shadow=0)
        tile.text(font, numeral, 64, 1, 6, shadow=0)
        if subtitle:
            tile.text(font, subtitle, 120, 1, 1, shadow=0)
        tile.text(font, "PLACEHOLDER", 132, 7)
        tile.save(out / f"tile-{game}.png")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    gen = sub.add_parser("generate-c", help="convert assets/boot PNGs to C")
    gen.add_argument("--asset-dir", required=True)
    gen.add_argument("--font", required=True)
    gen.add_argument("--out", required=True)
    ph = sub.add_parser("placeholders", help="write placeholder PNGs")
    ph.add_argument("--out-dir", required=True)
    ph.add_argument("--font", default=str(Path(__file__).resolve().parents[1] /
                                          "third_party/scummvm/graphics/fonts/consolefont.cpp"))
    args = parser.parse_args(argv)
    try:
        if args.command == "generate-c":
            source = generate_c(args.asset_dir, args.font)
            out = Path(args.out)
            if not out.exists() or out.read_text() != source:
                out.write_text(source)
        else:
            placeholders(args.out_dir, args.font)
    except AssetError as error:
        print(f"boot_assets: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
