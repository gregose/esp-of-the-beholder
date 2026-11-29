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
void compass(int *out) {
	Area a;
	compassArea(a);
	out[0] = a.x; out[1] = a.y; out[2] = a.w; out[3] = a.h;
}
int compass_flags() { return kCompassButtonFlags; }
int column_width(int w) { return automapColumnWidth(w); }
void map_buttons(int x, int y, int w, int h, int *out) {
	Area b[kNumAutomapButtons];
	automapButtons(x, y, w, h, b);
	for (int i = 0; i < kNumAutomapButtons; ++i) {
		out[4 * i] = b[i].x; out[4 * i + 1] = b[i].y; out[4 * i + 2] = b[i].w; out[4 * i + 3] = b[i].h;
	}
}
int map_button_at(int x, int y, int w, int h, int px, int py) {
	Area b[kNumAutomapButtons];
	automapButtons(x, y, w, h, b);
	return automapButtonAt(b, px, py);
}
int step_level(int level, int dir, unsigned flags, int n) { return automapStepLevel(level, dir, flags, n); }
int tap_action(int pressed, int released, unsigned mask) { return automapTapAction(pressed, released, mask); }
}
"""

PENDING, TAP, LONG, CANCEL = range(4)
NONE, FLOOR_UP, FLOOR_DOWN, BACK = -1, 0, 1, 2
# Compass art bounds (inclusive) from gui_drawCompass and the compass shapes:
# EOB1 shapes at (112,127), (77,154), (149,154); EOB2 offset by (+2,+4).
COMPASS_ART = {"eob1": (77, 127, 172, 163), "eob2": (79, 131, 174, 167)}


def upstream_step(level, key_up, flags, n):
    """The automap loop's own Up/Down browsing (automap_eob.cpp)."""
    lvl = level
    rng = range(level, n + 1) if key_up else range(level, 0, -1)
    for i in rng:
        if lvl != level:
            break
        if flags & (1 << (i - 1)):
            lvl = i
    return lvl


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


    def area(self, fn, *args):
        out = (ctypes.c_int * 4)()
        fn(*args, out)
        return tuple(out)

    def test_compass_area_covers_both_games_art_and_avoids_arrows(self):
        x, y, w, h = self.area(self.lib.compass)
        for x0, y0, x1, y1 in COMPASS_ART.values():
            self.assertLessEqual(x, x0)
            self.assertLessEqual(y, y0)
            self.assertGreaterEqual(x + w, x1)
            self.assertGreaterEqual(y + h, y1)
        # Inside the 176x56 bottom-left panel, clear of the arrows and the
        # dead strip right of them.
        self.assertGreaterEqual(x, 72)
        self.assertLessEqual(x + w, 176)
        self.assertGreaterEqual(y, 120)
        self.assertLessEqual(y + h, 176)
        for px in range(x, x + w + 1):
            for py in range(y, y + h + 1):
                self.assertEqual(self.lib.arrow_at(px, py), -1, (px, py))
        for px in range(68, 72):
            for py in range(121, 176):
                self.assertEqual(self.lib.arrow_at(px, py), -1, (px, py))

    def test_compass_fires_on_left_release_only(self):
        self.assertEqual(self.lib.compass_flags(), 0x400)

    def test_map_buttons_are_large_separate_and_inside_column(self):
        for ow, oh in ((1280, 720), (800, 480), (320, 200)):
            frame = 20
            cw = self.lib.column_width(ow)
            self.assertGreaterEqual(cw, 64)
            col = (frame, frame, cw, oh - 2 * frame)
            out = (ctypes.c_int * 12)()
            self.lib.map_buttons(*col, out)
            rects = [tuple(out[4 * i:4 * i + 4]) for i in range(3)]
            for bx, by, bw, bh in rects:
                self.assertEqual(bw, bh)
                self.assertGreaterEqual(bx, col[0])
                self.assertGreaterEqual(by, col[1])
                self.assertLessEqual(bx + bw, col[0] + col[2])
                self.assertLessEqual(by + bh, col[1] + col[3])
            up, down, back = rects
            self.assertLess(up[1] + up[3], down[1])
            self.assertLess(down[1] + down[3], back[1])
        self.lib.map_buttons(20, 20, self.lib.column_width(1280), 680, out)
        self.assertEqual(self.lib.column_width(1280), 142)
        self.assertGreaterEqual(out[2], 110)  # roughly 1 cm targets on the P4 panel

    def test_map_button_hit_test_is_half_open(self):
        out = (ctypes.c_int * 12)()
        col = (20, 20, 142, 680)
        self.lib.map_buttons(*col, out)
        for i in range(3):
            bx, by, bw, bh = out[4 * i:4 * i + 4]
            self.assertEqual(self.lib.map_button_at(*col, bx, by), i)
            self.assertEqual(self.lib.map_button_at(*col, bx + bw - 1, by + bh - 1), i)
            self.assertEqual(self.lib.map_button_at(*col, bx + bw, by), NONE)
            self.assertEqual(self.lib.map_button_at(*col, bx - 1, by), NONE)
        self.assertEqual(self.lib.map_button_at(*col, 600, 360), NONE)

    def test_floor_step_matches_upstream_keyboard_browsing(self):
        for n in (12, 16):
            for flags in (0, 1, 0b101, 0b1000000001, (1 << n) - 1, 0b0110110010010110 & ((1 << n) - 1)):
                for level in range(1, n + 1):
                    # FloorUp is the upstream Down key; FloorDown is Up.
                    self.assertEqual(self.lib.step_level(level, -1, flags, n),
                                     upstream_step(level, False, flags, n))
                    self.assertEqual(self.lib.step_level(level, 1, flags, n),
                                     upstream_step(level, True, flags, n))

    def test_tap_acts_only_on_release_over_same_enabled_button(self):
        every = 0b111
        self.assertEqual(self.lib.tap_action(BACK, BACK, every), BACK)
        self.assertEqual(self.lib.tap_action(FLOOR_UP, FLOOR_UP, every), FLOOR_UP)
        self.assertEqual(self.lib.tap_action(FLOOR_UP, FLOOR_DOWN, every), NONE)
        self.assertEqual(self.lib.tap_action(BACK, NONE, every), NONE)
        self.assertEqual(self.lib.tap_action(NONE, BACK, every), NONE)
        self.assertEqual(self.lib.tap_action(FLOOR_DOWN, FLOOR_DOWN, 1 << BACK), NONE)


if __name__ == "__main__":
    unittest.main()
