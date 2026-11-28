# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the production EOB particle effects (#35) on the host with a modelled clock.

The harness extracts Screen_EoB::drawExplosion (Magic Missile impact, via
EoBCoreEngine::explodeObject) and Screen_EoB::drawVortex (Cone of Cold) verbatim
from the vendored screen_eob.cpp and compiles them, with eob_anim_pacing.h,
against a minimal Screen_EoB stand-in: two 320x200 pages, a deterministic RNG
and a simulated millisecond clock. The upstream v2026.4.0 oracle is the same
source with the four helper call sites rewritten back to the upstream lines.

The modelled backend matches this firmware: OSystem::updateScreen() is rate
limited to 30 Hz, a present costs compose time and then waits for the next
Sunton panel refresh (13 MHz pixel clock, 816x496 total = 31.1 ms), and
delayMillis() sleeps whole 10 ms FreeRTOS ticks. Colour tables and _gfxMaxY
are synthetic because the real ones live in kyra.dat. These are timing-model
results, not device measurements. A Magic Missile miss never calls
explodeObject (magic_eob.cpp/timer_eob.cpp), so it never enters these loops.
"""

import ctypes
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GRAPHICS = ROOT / "third_party/scummvm/engines/kyra/graphics"
HEADER = GRAPHICS / "eob_anim_pacing.h"
SCREEN_EOB = GRAPHICS / "screen_eob.cpp"
PANEL_REFRESH_MS = 816 * 496 / 13000.0

FIXED_DUE = "if (EoBAnimPacing::frameDue<uint32>(ct, start, frameTimer)) {"
FIXED_PRESENTED = ("EoBAnimPacing::framePresented<uint32>(ct, _system->getMillis(), "
                   "frameDelay, start, frameTimer);")
UPSTREAM_DUE = "if (ct >= (start + (frameTimer >> 8))) {"
UPSTREAM_PRESENTED = (
    "uint32 diff = (_system->getMillis() - ct) << 8;",
    "if ((int32)diff > 0 && diff > frameDelay)",
    "\tstart += ((diff - frameDelay) >> 8);",
    "frameTimer += frameDelay;",
)


def production_effects():
    source = SCREEN_EOB.read_text()
    begin = source.index("void Screen_EoB::drawExplosion(")
    end = source.index("void Screen_EoB::fadeTextColor(")
    durations = "".join(re.findall(r"^#define (?:EXPLOSION|VORTEX)_ANIM_DURATION .*\n",
                                   source, re.M))
    return durations, source[begin:end]


def upstream_oracle(effects):
    def presented(match):
        indent = match.group(1)
        return "\n".join(indent + line for line in UPSTREAM_PRESENTED)
    effects, due = re.subn(re.escape(FIXED_DUE), UPSTREAM_DUE, effects)
    effects, done = re.subn(r"^([ \t]*)" + re.escape(FIXED_PRESENTED), presented, effects,
                            flags=re.M)
    assert due == done == 4, (due, done)
    return effects


SHIM = r"""
#include <assert.h>
#include <math.h>
#include <stdint.h>
#include <string.h>
#include "eob_anim_pacing.h"
typedef int16_t int16;
typedef uint8_t uint8;
typedef uint16_t uint16;
typedef int32_t int32;
typedef uint32_t uint32;
typedef unsigned int uint;

namespace {
struct Clock {
	double t, composeMs, refreshMs, tickMs, lastPresent;
	bool backendDirty;
	unsigned presents;
	uint32 millis() const { return (uint32)floor(t); }
	// EspGraphicsManager::updateScreen + board present.
	void backendUpdate() {
		if (t - lastPresent < 1000.0 / 30 || !backendDirty)
			return;
		lastPresent = t;
		t += composeMs;
		if (refreshMs > 0)
			t = ceil(t / refreshMs) * refreshMs;
		backendDirty = false;
		++presents;
	}
};

uint64_t fnv(uint64_t h, const void *data, size_t size) {
	const uint8 *p = (const uint8 *)data;
	for (size_t i = 0; i < size; ++i)
		h = (h ^ p[i]) * 1099511628211ull;
	return h;
}

Clock clk;
uint32 rngState;
}

namespace Kyra {
template<typename T> T CLIP(T v, T lo, T hi) { return v < lo ? lo : (v > hi ? hi : v); }

struct ScreenDim { uint16 sx, sy, w, h, col1, col2, line, column; };

struct RandomSource {
	uint32 next() { rngState = rngState * 1103515245u + 12345u; return rngState >> 16; }
	uint getRandomNumber(uint max) { return next() % (max + 1); }
	uint getRandomBit() { return next() & 1; }
	uint getRandomNumberRng(uint min, uint max) { return min + getRandomNumber(max - min); }
};

struct OSystem { uint32 getMillis() { return clk.millis(); } };

struct EoBCoreEngine {
	RandomSource _rnd;
	// KyraEngine_v1::delayUntil -> EoBCoreEngine::delay -> updateInput + delayMillis.
	void delayUntil(uint32 target) {
		while (clk.millis() < target) {
			clk.backendUpdate();
			if (clk.millis() >= target)
				break;
			clk.t = (floor(clk.t / clk.tickMs) + 1) * clk.tickMs;
		}
	}
};

class Screen_EoB {
public:
	enum { SCREEN_W = 320, SCREEN_H = 200 };
	OSystem *_system;
	EoBCoreEngine *_vm;
	int16 _gfxX, _gfxY;
	int _gfxCol, _curPage, _internalBytesPerPixel;
	const uint8 *_gfxMaxY;
	uint8 *_dsTempPage;
	uint8 page0[SCREEN_W * SCREEN_H], page2[SCREEN_W * SCREEN_H];
	ScreenDim dim5;
	uint64_t writes, frames;

	void hideMouse() {}
	void showMouse() {}
	const ScreenDim *getScreenDim(int) { return &dim5; }
	uint8 *page(int n) { return n ? page2 : page0; }
	int getPagePixel(int n, int x, int y) { return page(n)[y * SCREEN_W + x]; }
	void setPagePixel(int n, int x, int y, uint8 c) {
		int w[4] = { n, x, y, c };
		writes = fnv(writes, w, sizeof(w));
		page(n)[y * SCREEN_W + x] = c;
	}
	void setPagePixelHiCol(int, int, int, int) { assert(false); }
	bool posWithinRect(int posX, int posY, int x1, int y1, int x2, int y2) {
		return !(posX < x1 || posX > x2 || posY < y1 || posY > y2);
	}
	// Screen::updateScreen: over 50 1x1 dirty rects force a full update.
	void updateScreen() {
		if (clk.refreshMs == 0)
			frames = fnv(frames, page0, sizeof(page0));
		clk.t += 1.0;
		clk.backendDirty = true;
		clk.backendUpdate();
	}

	void drawExplosion(int scale, int radius, int numElements, int stepSize, int aspectRatio, const uint8 *colorTable, int colorTableSize);
	void drawVortex(int numElements, int radius, int stepSize, int, int disorder, const uint8 *colorTable, int colorTableSize);
};

@DURATIONS@
@EFFECTS@
} // End of namespace Kyra

namespace {
const uint8 kExplosionTbl[13] = { 15, 5, 15, 5, 6, 5, 6, 8, 6, 8, 6, 8, 0 };
const uint8 kVortexTbl[16] = { 15, 11, 11, 3, 3, 9, 9, 1, 1, 9, 9, 3, 3, 11, 11, 0 };
const uint8 kGfxMaxY[4] = { 119, 110, 100, 90 };
uint8 tempPage[4096];
Kyra::OSystem sys;
Kyra::EoBCoreEngine vm;
Kyra::Screen_EoB screen;
}

struct Result { double seconds; unsigned presents; uint64_t writes, frames, finalPage; };

// effect 0..3: explodeObject distance (dm) 0..3; effect 4: Cone of Cold.
extern "C" void run(int effect, double composeMs, double refreshMs, Result *r) {
	clk = { 5000.0, composeMs, refreshMs, 10.0, -1e9, false, 0 };
	rngState = 12345;
	Kyra::Screen_EoB &s = screen;
	memset(&s, 0, sizeof(s));
	s._system = &sys;
	s._vm = &vm;
	s._dsTempPage = tempPage;
	s._gfxMaxY = kGfxMaxY;
	s._internalBytesPerPixel = 1;
	s.dim5 = { 0, 0, 22, 120, 0, 0, 0, 0 };
	s.writes = s.frames = 14695981039346656037ull;
	// Scene behind the effect; _gfxCol matches page 2's background, as in explodeObject.
	for (int i = 0; i < Kyra::Screen_EoB::SCREEN_W * Kyra::Screen_EoB::SCREEN_H; ++i) {
		s.page0[i] = (uint8)(i * 7 + i / 320);
		s.page2[i] = (i % 23) ? 0 : 4;
	}
	s._gfxX = 88 + 24;
	s._gfxY = 48;
	s._gfxCol = 0;
	uint32 begin = clk.millis();
	static const int kDist[4][5] = {
		{ 3, 147, 35, 20, 7 }, { 2, 147, 35, 20, 7 }, { 1, 147, 35, 20, 7 }, { 0, 460, 50, 20, 4 } };
	if (effect < 4)
		s.drawExplosion(kDist[effect][0], kDist[effect][1], kDist[effect][2], kDist[effect][3],
		                kDist[effect][4], kExplosionTbl, sizeof(kExplosionTbl));
	else
		s.drawVortex(150, 50, 10, 1, 100, kVortexTbl, sizeof(kVortexTbl));
	r->seconds = (clk.millis() - begin) / 1000.0;
	r->presents = clk.presents;
	r->writes = s.writes;
	r->frames = s.frames;
	r->finalPage = fnv(14695981039346656037ull, s.page0, sizeof(s.page0));
}

extern "C" void presented(uint32 began, uint32 ended, uint32 *start, uint32 *frameTimer) {
	Kyra::EoBAnimPacing::framePresented<uint32>(began, ended, (1000 << 8) / 60, *start, *frameTimer);
}
extern "C" int due(uint32 now, uint32 start, uint32 frameTimer) {
	return Kyra::EoBAnimPacing::frameDue<uint32>(now, start, frameTimer);
}
"""


class Result(ctypes.Structure):
    _fields_ = [("seconds", ctypes.c_double), ("presents", ctypes.c_uint),
                ("writes", ctypes.c_uint64), ("frames", ctypes.c_uint64),
                ("final_page", ctypes.c_uint64)]


class EoBAnimPacingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        durations, effects = production_effects()
        cls.libs = {}
        for name, source in (("fixed", effects), ("upstream", upstream_oracle(effects))):
            shim = Path(cls.temp.name) / f"{name}.cpp"
            shim.write_text(SHIM.replace("@DURATIONS@", durations).replace("@EFFECTS@", source))
            library = Path(cls.temp.name) / f"{name}.so"
            subprocess.run([shutil.which("c++") or "c++", "-std=c++11", "-O1", "-Wall",
                            "-Wno-unused-parameter", "-Werror", "-shared", "-fPIC",
                            "-I", str(HEADER.parent), str(shim), "-o", str(library)],
                           check=True)
            lib = ctypes.CDLL(str(library))
            lib.run.argtypes = [ctypes.c_int, ctypes.c_double, ctypes.c_double,
                                ctypes.POINTER(Result)]
            cls.libs[name] = lib
        cls.lib = cls.libs["fixed"]

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def run_effect(self, name, effect, compose_ms, refresh_ms=PANEL_REFRESH_MS):
        result = Result()
        self.libs[name].run(effect, compose_ms, refresh_ms, ctypes.byref(result))
        return result

    def test_production_loops_use_the_pacing_helper(self):
        _, effects = production_effects()
        self.assertEqual(effects.count(FIXED_DUE), 4)
        self.assertEqual(effects.count(FIXED_PRESENTED), 4)
        self.assertNotIn(UPSTREAM_DUE, effects)
        self.assertNotIn("frameTimer += frameDelay", effects)

    def test_upstream_impact_explosion_stalls_once_a_present_spans_two_refreshes(self):
        self.assertLess(self.run_effect("upstream", 0, 28.0).seconds, 1.5)
        stalled = self.run_effect("upstream", 0, 35.0)
        self.assertGreater(stalled.seconds, 60.0)
        self.assertGreater(stalled.presents, 2000)

    def test_fixed_effects_stay_short_on_sunton_timing(self):
        # Against the fast-present schedule, each present may add at most its
        # compose time plus two panel refreshes; presents must not multiply.
        for effect in range(5):
            fast = self.run_effect("fixed", effect, 2.0, 0.0)
            for compose_ms in (2.0, 12.0, 28.0, 31.0, 35.0, 60.0, 90.0):
                with self.subTest(effect=effect, compose_ms=compose_ms):
                    result = self.run_effect("fixed", effect, compose_ms)
                    budget = fast.seconds + result.presents * (compose_ms + 2 * PANEL_REFRESH_MS) / 1000
                    self.assertLess(result.seconds, budget)
                    self.assertLessEqual(result.presents, fast.presents * 11 // 10 + 3)
                    if effect < 4:
                        self.assertLess(result.seconds, 3.0)

    def test_slow_presents_keep_the_drawn_effect(self):
        for effect in range(5):
            with self.subTest(effect=effect):
                fixed = self.run_effect("fixed", effect, 35.0)
                upstream = self.run_effect("upstream", effect, 35.0)
                self.assertEqual(fixed.writes, upstream.writes)
                self.assertEqual(fixed.final_page, upstream.final_page)

    def test_fast_presents_keep_upstream_schedule_and_frames(self):
        for effect in range(5):
            for compose_ms in (0.0, 2.0, 10.0):
                with self.subTest(effect=effect, compose_ms=compose_ms):
                    fixed = self.run_effect("fixed", effect, compose_ms, 0.0)
                    upstream = self.run_effect("upstream", effect, compose_ms, 0.0)
                    self.assertEqual(
                        (fixed.seconds, fixed.presents, fixed.writes, fixed.frames,
                         fixed.final_page),
                        (upstream.seconds, upstream.presents, upstream.writes,
                         upstream.frames, upstream.final_page))

    def call_presented(self, began, ended, start, frame_timer):
        start, frame_timer = ctypes.c_uint32(start), ctypes.c_uint32(frame_timer)
        self.lib.presented(began, ended, ctypes.byref(start), ctypes.byref(frame_timer))
        return start.value, frame_timer.value

    def test_fast_update_advances_one_frame(self):
        frame = (1000 << 8) // 60
        self.assertEqual(self.call_presented(1016, 1020, 1000, frame), (1000, 2 * frame))

    def test_slow_update_shifts_start_and_waits_one_frame_after_it_ends(self):
        frame = (1000 << 8) // 60
        start, frame_timer = self.call_presented(1016, 1056, 1000, frame)
        self.assertEqual(start, 1000 + ((40 << 8) - frame) // 256)
        self.assertFalse(self.lib.due(1056, start, frame_timer))
        self.assertFalse(self.lib.due(1071, start, frame_timer))
        self.assertTrue(self.lib.due(1072, start, frame_timer))

    def test_backwards_clock_does_not_shift_start(self):
        frame = (1000 << 8) // 60
        self.assertEqual(self.call_presented(0x10, 0x08, 0, frame), (0, 2 * frame))


if __name__ == "__main__":
    unittest.main()
