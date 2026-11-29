"""Check the #71 boot selector's game scan and drawing code.

``main/game_catalog.c``, ``main/boot_ui.c`` and ``main/resume_state.c`` are
compiled with the C generated from the committed ``assets/boot`` PNGs into a
host shared library, so these tests exercise the production code.
"""

import ctypes
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from tools import boot_assets

ROOT = Path(__file__).resolve().parents[1]
FONT = ROOT / "third_party/scummvm/graphics/fonts/consolefont.cpp"
W, H = 320, 200


class Presence(ctypes.Structure):
    _fields_ = [("found", ctypes.c_bool), ("path", ctypes.c_char * 160)]


class Image(ctypes.Structure):
    _fields_ = [("width", ctypes.c_int), ("height", ctypes.c_int), ("colors", ctypes.c_int),
                ("palette", ctypes.POINTER(ctypes.c_uint16)),
                ("pixels", ctypes.POINTER(ctypes.c_uint8))]


class Entry(ctypes.Structure):
    _fields_ = [("title", ctypes.c_char_p), ("tile", ctypes.POINTER(Image)),
                ("available", ctypes.c_bool)]


class Rect(ctypes.Structure):
    _fields_ = [("x", ctypes.c_int), ("y", ctypes.c_int), ("w", ctypes.c_int),
                ("h", ctypes.c_int)]


Lines = (ctypes.c_char * 65) * 3


class BootUiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        out = Path(cls.temp.name)
        generated = out / "boot_assets_data.c"
        generated.write_text(boot_assets.generate_c(ROOT / "assets/boot", FONT))
        library = out / "libbootui.so"
        subprocess.run([shutil.which("cc") or "cc", "-std=c11", "-D_POSIX_C_SOURCE=200809L",
                        "-D_DEFAULT_SOURCE", "-Wall", "-Wextra", "-Werror", "-shared", "-fPIC",
                        f"-I{ROOT / 'main'}", str(ROOT / "main/boot_ui.c"),
                        str(ROOT / "main/game_catalog.c"), str(ROOT / "main/resume_state.c"),
                        str(generated), "-o", str(library)], check=True)
        lib = cls.lib = ctypes.CDLL(str(library))
        lib.game_catalog_scan.argtypes = [ctypes.c_char_p, ctypes.POINTER(Presence)]
        lib.game_catalog_scan.restype = ctypes.c_size_t
        lib.game_catalog_find.argtypes = [ctypes.c_char_p]
        lib.game_catalog_dir_has_game.argtypes = [ctypes.c_char_p, ctypes.c_size_t]
        lib.game_catalog_dir_has_game.restype = ctypes.c_bool
        lib.boot_ui_grey.argtypes = [ctypes.c_uint16]
        lib.boot_ui_grey.restype = ctypes.c_uint16
        lib.boot_ui_hit_test.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_size_t]
        lib.boot_ui_slot_rect.argtypes = [ctypes.c_size_t, ctypes.c_size_t]
        lib.boot_ui_slot_rect.restype = Rect
        lib.boot_ui_build_info.argtypes = [Lines] + [ctypes.c_char_p] * 2 + [ctypes.c_bool] + \
            [ctypes.c_char_p] * 3
        lib.boot_ui_render_selector.argtypes = [ctypes.c_void_p, ctypes.POINTER(Image),
                                                ctypes.POINTER(Entry), ctypes.c_size_t,
                                                ctypes.c_int]
        lib.boot_ui_render_splash.argtypes = [ctypes.c_void_p, ctypes.POINTER(Image), Lines]
        lib.boot_ui_loading_info.argtypes = [Lines, ctypes.c_char_p, ctypes.c_char_p]
        cls.count = ctypes.c_size_t.in_dll(lib, "game_catalog_count").value
        cls.tiles = {name: ctypes.pointer(Image.in_dll(lib, f"boot_image_tile_{name}"))
                     for name in ("eob", "eob2")}

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.root = Path(self.dir.name)

    def tearDown(self):
        self.dir.cleanup()

    def touch(self, relative):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"")
        return path.parent

    def scan(self):
        out = (Presence * self.count)()
        found = self.lib.game_catalog_scan(str(self.root).encode(), out)
        return found, [p.path.decode() if p.found else None for p in out]

    def test_catalog_lists_eob_then_eob2(self):
        self.assertEqual(self.count, 2)
        self.assertEqual(self.lib.game_catalog_find(b"eob"), 0)
        self.assertEqual(self.lib.game_catalog_find(b"eob2"), 1)
        self.assertEqual(self.lib.game_catalog_find(b"kyra1"), -1)

    def test_scan_finds_games_case_insensitively_up_to_depth_two(self):
        eob = self.touch("EOB/eobdata3.pak")
        eob2 = self.touch("Gold Box/Darkmoon/LEVEL15.INF")
        self.assertEqual(self.scan(), (2, [str(eob), str(eob2)]))
        self.assertTrue(self.lib.game_catalog_dir_has_game(str(eob).encode(), 0))
        self.assertFalse(self.lib.game_catalog_dir_has_game(str(eob).encode(), 1))

    def test_scan_ignores_deeper_and_hidden_directories(self):
        self.touch("a/b/c/EOBDATA3.PAK")
        self.touch(".trash/LEVEL15.INF")
        (self.root / "EOBDATA3.PAK").mkdir()
        self.assertEqual(self.scan(), (0, [None, None]))
        self.assertFalse(self.lib.game_catalog_dir_has_game(str(self.root).encode(), 0))

    def test_scan_is_deterministic_and_root_markers_count(self):
        self.touch("zeta/EOBDATA3.PAK")
        first = self.touch("Alpha/EOBDATA3.PAK")
        self.touch("level15.inf")
        self.assertEqual(self.scan(), (2, [str(first), str(self.root)]))

    def test_missing_root_finds_nothing(self):
        self.root = self.root / "missing"
        self.assertEqual(self.scan(), (0, [None, None]))

    def test_hit_test_covers_tiles_frames_and_captions(self):
        left, right = self.lib.boot_ui_slot_rect(0, 2), self.lib.boot_ui_slot_rect(1, 2)
        self.assertEqual((left.x, right.x, left.y, left.w, left.h), (28, 172, 31, 120, 150))
        hit = self.lib.boot_ui_hit_test
        self.assertEqual(hit(28, 31, 2), 0)
        self.assertEqual(hit(25, 28, 2), 0)
        self.assertEqual(hit(250, 195, 2), 1)
        self.assertEqual(hit(160, 100, 2), -1)
        self.assertEqual(hit(100, 10, 2), -1)
        self.assertEqual(hit(60, 100, 1), -1)
        self.assertEqual(hit(160, 100, 1), 0)

    def test_grey_is_dim_and_neutral(self):
        grey = self.lib.boot_ui_grey(0xFFFF)
        r, g, b = grey >> 11, (grey >> 5) & 63, grey & 31
        self.assertEqual((r, g >> 1), (b, b))
        self.assertTrue(10 <= r <= 15)
        self.assertEqual(self.lib.boot_ui_grey(0), 0)

    def build_info(self, date=b"May  3 2026", dirty=False):
        lines = Lines()
        self.lib.boot_ui_build_info(lines, b"Waveshare ESP32-P4-WIFI6-Touch-LCD-5",
                                    b"0123456789abcdef", dirty, date, b"v6.1.1", b"v2026.4.0")
        return [line.value.decode() for line in lines]

    def test_build_info_lines(self):
        self.assertEqual(self.build_info(), [
            "Waveshare ESP32-P4-WIFI6-Touch-LCD-5",
            "build 0123456789ab 2026-05-03 IDF v6.1.1",
            "Powered by ScummVM v2026.4.0"])
        self.assertIn("0123456789ab vendor-dirty Xyz 3 2026",
                      self.build_info(b"Xyz 3 2026", True)[1])
        for line in self.build_info():
            self.assertLessEqual(len(line) * 5, W)

    def render_selector(self, available, selected, titles=(b"Eye of the Beholder",
                                                         b"Eye of the Beholder II")):
        canvas = (ctypes.c_uint16 * (W * H))()
        entries = (Entry * 2)(Entry(titles[0], self.tiles["eob"], available[0]),
                              Entry(titles[1], self.tiles["eob2"], available[1]))
        self.lib.boot_ui_render_selector(canvas, None, entries, 2, selected)
        return canvas

    def test_selector_greys_missing_games_and_frames_selection(self):
        both = self.render_selector((True, True), 0)
        missing = self.render_selector((True, False), 0)
        right = self.lib.boot_ui_slot_rect(1, 2)
        left = self.lib.boot_ui_slot_rect(0, 2)
        inside = lambda c, r: [c[y * W + x] for y in range(r.y, r.y + r.h)
                               for x in range(r.x, r.x + r.w)]
        self.assertEqual(inside(both, left), inside(missing, left))
        self.assertEqual(inside(missing, right),
                         [self.lib.boot_ui_grey(p) for p in inside(both, right)])
        self.assertEqual(both[(left.y - 2) * W + left.x], 0xE588)
        self.assertNotEqual(both[(right.y - 2) * W + right.x], 0xE588)
        caption = lambda c: [c[y * W + x] for y in range(189, 197)
                             for x in range(right.x - 10, right.x + right.w + 10)]
        self.assertIn(0xA490, caption(missing))
        self.assertNotIn(0xA490, caption(both))
        # Found games show the same action caption, not their title.
        renamed = self.render_selector((True, True), 0, (b"X", b"Y"))
        self.assertEqual(caption(both), caption(renamed))
        self.assertIn(0xF716, caption(both))

    def test_missing_tile_art_falls_back_to_stone(self):
        canvas = (ctypes.c_uint16 * (W * H))()
        entries = (Entry * 1)(Entry(b"Eye of the Beholder", None, True))
        self.lib.boot_ui_render_selector(canvas, None, entries, 1, -1)
        r = self.lib.boot_ui_slot_rect(0, 1)
        self.assertEqual(canvas[(r.y + 2) * W + r.x + 2], 0x4209)
        self.assertIn(0xF716, list(canvas))

    def test_splash_draws_build_info_in_the_reserved_band(self):
        canvas = (ctypes.c_uint16 * (W * H))(*([0x1234] * (W * H)))
        lines = Lines()
        for i, text in enumerate((b"A", b"B", b"C")):
            lines[i].value = text
        self.lib.boot_ui_render_splash(canvas, None, lines)
        text_rows = {i // W for i, p in enumerate(canvas) if p == 0xF716}
        self.assertTrue(text_rows)
        self.assertTrue(all(166 <= y < 200 for y in text_rows))
        self.assertEqual(canvas[0], 0)

    def test_loading_info_replaces_build_info_and_keeps_the_credit(self):
        lines = Lines()
        self.lib.boot_ui_loading_info(lines, b"Eye of the Beholder II", b"v2026.4.0")
        self.assertEqual([line.value.decode() for line in lines], [
            "", "Loading Eye of the Beholder II...", "Powered by ScummVM v2026.4.0"])


if __name__ == "__main__":
    unittest.main()
