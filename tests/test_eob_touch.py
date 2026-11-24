# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the EOB touch decision helpers in the vendored engine on the host."""

import ctypes
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HEADER = ROOT / "third_party/scummvm/engines/kyra/engine/eob_touch.h"

SHIM = """
#include "eob_touch.h"
using namespace Kyra::EoBTouch;
extern "C" {
int classify(unsigned e, int m, bool in, bool rel, unsigned lp, int tol) {
	return classifyPress(e, m, in, rel, lp, tol);
}
int distance(int dx, int dy) { return moveDistance(dx, dy); }
unsigned interval(int def) { return repeatInterval(def, 250, 400); }
bool reached(unsigned now, unsigned due) { return timeReached(now, due); }
int arrow_at(int x, int y) {
	int hit = -1;
	for (int def = 0; def < 100; ++def) {
		Area area;
		if (arrowArea(def, area) && areaContains(area, x, y))
			hit = hit == -1 ? def : -2;
	}
	return hit;
}
}
"""

PENDING, TAP, LONG, CANCEL = range(4)


class EoBTouchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        shim = Path(cls.temp.name) / "shim.cpp"
        shim.write_text(SHIM)
        library = Path(cls.temp.name) / "eob_touch.so"
        subprocess.run([shutil.which("c++") or "c++", "-std=c++11", "-Wall", "-Wextra",
                        "-Werror", "-shared", "-fPIC", "-I", str(HEADER.parent),
                        str(shim), "-o", str(library)], check=True)
        cls.lib = ctypes.CDLL(str(library))
        cls.lib.classify.argtypes = [ctypes.c_uint, ctypes.c_int, ctypes.c_bool,
                                     ctypes.c_bool, ctypes.c_uint, ctypes.c_int]

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def classify(self, elapsed, moved=0, inside=True, released=False):
        return self.lib.classify(elapsed, moved, inside, released, 450, 8)

    def test_release_before_threshold_inside_is_tap(self):
        self.assertEqual(self.classify(100, released=True), TAP)
        self.assertEqual(self.classify(449, moved=8, released=True), TAP)

    def test_release_outside_slot_does_nothing(self):
        self.assertEqual(self.classify(100, inside=False, released=True), CANCEL)

    def test_hold_reaches_long_press_at_threshold(self):
        self.assertEqual(self.classify(449), PENDING)
        self.assertEqual(self.classify(450), LONG)

    def test_long_press_needs_finger_still_on_slot(self):
        self.assertEqual(self.classify(450, inside=False), CANCEL)

    def test_moving_past_tolerance_cancels_early(self):
        self.assertEqual(self.classify(50, moved=9), CANCEL)
        self.assertEqual(self.classify(100, moved=9, released=True), CANCEL)

    def test_distance_is_chebyshev(self):
        self.assertEqual(self.lib.distance(-3, 7), 7)
        self.assertEqual(self.lib.distance(8, -8), 8)

    def test_arrow_areas_tile_compass_panel_once(self):
        for y in range(121, 176):
            for x in range(0, 68):
                self.assertIn(self.lib.arrow_at(x, y), range(49, 55), (x, y))
        self.assertEqual(self.lib.arrow_at(68, 130), -1)
        self.assertEqual(self.lib.arrow_at(10, 120), -1)
        self.assertEqual(self.lib.arrow_at(10, 176), -1)

    def test_arrow_areas_cover_stock_arrow_centres(self):
        stock = {49: (24, 128), 50: (24, 144), 51: (3, 144), 52: (45, 144),
                 53: (3, 128), 54: (45, 128)}
        for def_, (x, y) in stock.items():
            self.assertEqual(self.lib.arrow_at(x + 10, y + 8), def_)

    def test_turns_repeat_slower_than_steps(self):
        self.assertEqual([self.lib.interval(d) for d in range(49, 55)],
                         [250, 250, 250, 250, 400, 400])

    def test_repeat_clock_survives_wraparound(self):
        self.lib.reached.restype = ctypes.c_bool
        self.lib.reached.argtypes = [ctypes.c_uint, ctypes.c_uint]
        self.assertFalse(self.lib.reached(99, 100))
        self.assertTrue(self.lib.reached(100, 100))
        self.assertTrue(self.lib.reached(5, 0xFFFFFFF0))
        self.assertFalse(self.lib.reached(0xFFFFFFF0, 5))


if __name__ == "__main__":
    unittest.main()
