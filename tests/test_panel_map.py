# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the production panel-to-game mapping without ESP-IDF or hardware."""

import ctypes
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class Rect(ctypes.Structure):
    _fields_ = [("x", ctypes.c_int), ("y", ctypes.c_int),
                ("w", ctypes.c_int), ("h", ctypes.c_int)]


class PanelMapTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        library = Path(cls.temp.name) / "panel_map.so"
        subprocess.run([shutil.which("cc") or "cc", "-std=c11", "-Wall", "-Wextra",
                        "-Werror", "-shared", "-fPIC", str(ROOT / "main/panel_map.c"),
                        "-o", str(library)], check=True)
        cls.lib = ctypes.CDLL(str(library))
        cls.lib.panel_fit_rect.argtypes = [ctypes.c_int] * 4
        cls.lib.panel_fit_rect.restype = Rect
        cls.lib.panel_map_point.argtypes = [
            ctypes.POINTER(Rect), *[ctypes.c_int] * 6,
            ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_int),
        ]
        cls.lib.panel_map_point.restype = ctypes.c_bool

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def fit(self, pw, ph, gw=320, gh=200):
        r = self.lib.panel_fit_rect(pw, ph, gw, gh)
        return r.x, r.y, r.w, r.h

    def map(self, pw, ph, px, py, gw=320, gh=200):
        rect = self.lib.panel_fit_rect(pw, ph, gw, gh)
        x, y = ctypes.c_int(), ctypes.c_int()
        ok = self.lib.panel_map_point(ctypes.byref(rect), pw, ph, gw, gh, px, py,
                                      ctypes.byref(x), ctypes.byref(y))
        return (x.value, y.value) if ok else None

    def test_sunton_fit_has_side_borders(self):
        self.assertEqual(self.fit(800, 480), (16, 0, 768, 480))

    def test_side_borders_clamp_to_edge_columns(self):
        self.assertEqual(self.map(800, 480, 0, 300), (0, 125))
        self.assertEqual(self.map(800, 480, 15, 300), (0, 125))
        self.assertEqual(self.map(800, 480, 16, 300), (0, 125))
        self.assertEqual(self.map(800, 480, 799, 479), (319, 199))
        self.assertEqual(self.map(800, 480, 784, 0), (319, 0))

    def test_points_outside_panel_are_rejected(self):
        for point in ((-1, 10), (800, 10), (10, 480), (10, -1)):
            self.assertIsNone(self.map(800, 480, *point))

    def test_top_bottom_borders_clamp_on_other_geometries(self):
        # A square panel letterboxes top and bottom instead of the sides.
        self.assertEqual(self.fit(720, 720), (0, 135, 720, 450))
        self.assertEqual(self.map(720, 720, 360, 0), (160, 0))
        self.assertEqual(self.map(720, 720, 360, 719), (160, 199))
        # A wide panel letterboxes the sides with different scale.
        x, _, w, h = self.fit(1024, 600)
        self.assertEqual((w, h), (960, 600))
        self.assertEqual(self.map(1024, 600, x - 1, 300), (0, 100))


if __name__ == "__main__":
    unittest.main()
