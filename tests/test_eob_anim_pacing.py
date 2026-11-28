# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the EOB explosion frame pacing (#35) on the host with a modelled clock.

The shim compiles the vendored eob_anim_pacing.h and replays the particle loop of
Screen_EoB::drawExplosion (Magic Missile impact: 35 particles, the 13-entry DOS
colour table) against a simulated millisecond clock. The modelled backend matches
this firmware: OSystem::updateScreen() is rate limited to 30 Hz, a present costs
compose time and then waits for the next Sunton panel refresh (13 MHz pixel clock,
816x496 total = 31.1 ms), and delayMillis() sleeps whole 10 ms FreeRTOS ticks.
These are timing-model results, not device measurements.
"""

import ctypes
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HEADER = ROOT / "third_party/scummvm/engines/kyra/graphics/eob_anim_pacing.h"
PANEL_REFRESH_MS = 816 * 496 / 13000.0

SHIM = r"""
#include <math.h>
#include <stdint.h>
#include "eob_anim_pacing.h"
using namespace Kyra::EoBAnimPacing;
typedef uint32_t uint32;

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
	// Screen::updateScreen with a forced full update (over 50 dirty pixels).
	void kyraUpdate() {
		t += 1.0;
		backendDirty = true;
		backendUpdate();
	}
	// KyraEngine_v1::delayUntil -> EoBCoreEngine::delay -> updateInput + delayMillis.
	void delayUntil(uint32 target) {
		while (millis() < target) {
			backendUpdate();
			if (millis() >= target)
				break;
			t = (floor(t / tickMs) + 1) * tickMs;
		}
	}
};

uint32 rng = 12345;
int rnd(int lo, int hi) {
	rng = rng * 1103515245u + 12345u;
	return lo + (int)((rng >> 16) % (uint32)(hi - lo + 1));
}

const unsigned char kTable[13] = { 15, 5, 15, 5, 6, 5, 6, 8, 6, 8, 6, 8, 0 };
}

extern "C" double explosion(int fixed, double composeMs, double refreshMs, unsigned *presents, unsigned *steps) {
	Clock c = { 5000.0, composeMs, refreshMs, 10.0, -1e9, false, 0 };
	rng = 12345;
	const int numElements = 35, scale = 2;
	int ptr7[35], ptr8[35];
	for (int i = 0; i < numElements; i++) {
		ptr7[i] = rnd(1024 / 20, 2048 / 20);
		ptr8[i] = scale << 8;
	}
	const uint32 playSpeedDelay = 500 << 3;
	uint32 frameDelay = (1000 << 8) / 60, playSpeedTimer = 0, frameTimer = frameDelay;
	uint32 start = c.millis(), begin = start;
	*steps = 0;

	auto step = [&]() {
		++*steps;
		c.t += 0.003;
		playSpeedTimer += playSpeedDelay;
		uint32 ct = c.millis();
		if (fixed) {
			if (frameDue<uint32>(ct, start, frameTimer)) {
				c.kyraUpdate();
				framePresented<uint32>(ct, c.millis(), frameDelay, start, frameTimer);
			}
		} else if (ct >= (start + (frameTimer >> 8))) {
			// Upstream v2026.4.0 pacing, kept here as the regression oracle.
			c.kyraUpdate();
			uint32 diff = (c.millis() - ct) << 8;
			if ((int32_t)diff > 0 && diff > frameDelay)
				start += ((diff - frameDelay) >> 8);
			frameTimer += frameDelay;
		}
		if (c.millis() < (start + (playSpeedTimer >> 15)))
			c.delayUntil(start + (playSpeedTimer >> 15));
	};

	for (int l = 2; l;) {
		if (l != 2)
			for (int i = numElements - 1; i >= 0; i--)
				step();
		l = 0;
		for (int i = 0; i < numElements; i++) {
			ptr8[i] += ptr7[i];
			if (kTable[ptr8[i] >> 8])
				l = 1;
			else
				ptr7[i] = 0;
			step();
		}
	}
	c.kyraUpdate();
	*presents = c.presents;
	return (c.millis() - begin) / 1000.0;
}

extern "C" void presented(uint32 began, uint32 ended, uint32 *start, uint32 *frameTimer) {
	framePresented<uint32>(began, ended, (1000 << 8) / 60, *start, *frameTimer);
}
extern "C" int due(uint32 now, uint32 start, uint32 frameTimer) {
	return frameDue<uint32>(now, start, frameTimer);
}
"""


class EoBAnimPacingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        shim = Path(cls.temp.name) / "shim.cpp"
        shim.write_text(SHIM)
        library = Path(cls.temp.name) / "eob_anim_pacing.so"
        subprocess.run([shutil.which("c++") or "c++", "-std=c++11", "-O1", "-Wall", "-Wextra",
                        "-Werror", "-shared", "-fPIC", "-I", str(HEADER.parent),
                        str(shim), "-o", str(library)], check=True)
        cls.lib = ctypes.CDLL(str(library))
        cls.lib.explosion.restype = ctypes.c_double
        cls.lib.explosion.argtypes = [ctypes.c_int, ctypes.c_double, ctypes.c_double,
                                      ctypes.POINTER(ctypes.c_uint), ctypes.POINTER(ctypes.c_uint)]

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def explosion(self, fixed, compose_ms, refresh_ms=PANEL_REFRESH_MS):
        presents, steps = ctypes.c_uint(), ctypes.c_uint()
        seconds = self.lib.explosion(fixed, compose_ms, refresh_ms,
                                     ctypes.byref(presents), ctypes.byref(steps))
        return seconds, presents.value, steps.value

    def test_upstream_pacing_stalls_once_a_present_spans_two_panel_refreshes(self):
        self.assertLess(self.explosion(False, 28.0)[0], 1.0)
        seconds, presents, steps = self.explosion(False, 35.0)
        self.assertGreater(steps, 3000)
        self.assertGreater(seconds, 60.0)
        self.assertGreater(presents, steps * 9 // 10)

    def test_fixed_pacing_keeps_impact_explosion_short_on_sunton_timing(self):
        for compose_ms in (2.0, 12.0, 28.0, 31.0, 35.0, 60.0, 90.0):
            with self.subTest(compose_ms=compose_ms):
                seconds, presents, _ = self.explosion(True, compose_ms)
                self.assertLess(seconds, 2.0)
                self.assertGreaterEqual(presents, 10)
                self.assertLess(presents, 20)

    def test_fast_presents_keep_upstream_schedule(self):
        for compose_ms in (0.0, 2.0, 10.0):
            with self.subTest(compose_ms=compose_ms):
                self.assertEqual(self.explosion(True, compose_ms, 0.0),
                                 self.explosion(False, compose_ms, 0.0))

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
