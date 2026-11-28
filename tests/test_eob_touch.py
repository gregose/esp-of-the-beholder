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
// Dialog-relative save-slot layout: rows from numRows, counter right edge, Cancel.
static SaveSlotLayout slot_layout(int rows, int counterRight, bool zh) {
	SaveSlotLayout l = { 20, 17, 14, rows, counterRight, 118, zh ? 125 : 126, zh ? 18 : 14, 144 };
	return l;
}
int page_at(int rows, int counterRight, int x, int y) {
	return saveSlotPageAt(slot_layout(rows, counterRight, false), x, y);
}
bool page_button(int rows, int counterRight, int zh, int dir, int *out) {
	Area b;
	if (!saveSlotPageButton(slot_layout(rows, counterRight, zh), dir, b))
		return false;
	out[0] = b.x; out[1] = b.y; out[2] = b.w; out[3] = b.h;
	return true;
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

    def in_slot_row(self, rows, x, y):
        # getHighlightSlot's inclusive row rectangles and Cancel.
        row = any(4 <= x <= 167 and 20 + i * 17 <= y <= 34 + i * 17 for i in range(rows))
        return row or (118 <= x <= 171 and 126 <= y <= 140)

    def test_page_areas_fill_gap_without_touching_rows_or_cancel(self):
        for rows in (5, 6):
            last_row_bottom = 20 + (rows - 1) * 17 + 14
            hits = {-1: set(), 1: set()}
            for y in range(0, 150):
                for x in range(0, 180):
                    dir_ = self.lib.page_at(rows, 47, x, y)
                    if dir_:
                        self.assertFalse(self.in_slot_row(rows, x, y), (rows, x, y))
                        hits[dir_].add((x, y))
            for dir_, pts in hits.items():
                xs, ys = {p[0] for p in pts}, {p[1] for p in pts}
                self.assertEqual((min(ys), max(ys)), (last_row_bottom + 1, 143), (rows, dir_))
                self.assertGreaterEqual(max(xs) - min(xs) + 1, 30, (rows, dir_))
            self.assertLess(max(x for x, _ in hits[-1]), min(x for x, _ in hits[1]))
            self.assertEqual(min(x for x, _ in hits[-1]), 49)
            self.assertEqual(max(x for x, _ in hits[1]), 117)

    def test_page_buttons_sit_inside_their_areas_on_cancel_row(self):
        out = (ctypes.c_int * 4)()
        for zh, (cy, ch) in ((0, (126, 14)), (1, (125, 18))):
            for dir_ in (-1, 1):
                self.assertTrue(self.lib.page_button(6, 47, zh, dir_, out))
                x, y, w, h = out
                self.assertEqual((y, h), (cy, ch))
                self.assertEqual(self.lib.page_at(6, 47, x, y), dir_)
                self.assertEqual(self.lib.page_at(6, 47, x + w - 1, y + h - 1), dir_)

    def test_page_buttons_disabled_when_gap_too_narrow(self):
        out = (ctypes.c_int * 4)()
        self.assertFalse(self.lib.page_button(6, 70, 0, 1, out))
        self.assertEqual(self.lib.page_at(6, 70, 100, 130), 0)
        self.assertFalse(self.lib.page_button(6, 47, 0, 0, out))


if __name__ == "__main__":
    unittest.main()
