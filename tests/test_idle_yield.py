# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the production idle-yield policy (#81) against modelled engine loops.

KyraRpgEngine::processDialogue() (EOB2 NPC dialogue and choice menus such as
"Enter Castle Darkmoon") polls input and redraws without ever sleeping. On the
Waveshare that starved IDLE1 and tripped the task watchdog every 5 s. The
backend now forces a one-tick sleep from pollEvent() after
IDLE_YIELD_MAX_BUSY_US of busy polling; loops that already sleep are untouched.
"""

import ctypes
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TICK_US = 10000  # CONFIG_FREERTOS_HZ=100
WATCHDOG_US = 5000000


class State(ctypes.Structure):
    _fields_ = [("last_sleep_us", ctypes.c_int64)]


class IdleYieldTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        library = Path(cls.temp.name) / "idle_yield.so"
        subprocess.run([shutil.which("cc") or "cc", "-std=c11", "-Wall", "-Wextra",
                        "-Werror", "-shared", "-fPIC", "-I", str(ROOT / "main"),
                        str(ROOT / "main/idle_yield.c"), "-o", str(library)], check=True)
        cls.lib = ctypes.CDLL(str(library))
        cls.lib.idle_yield_due.argtypes = [ctypes.POINTER(State), ctypes.c_int64]
        cls.lib.idle_yield_due.restype = ctypes.c_bool
        cls.lib.idle_yield_slept.argtypes = [ctypes.POINTER(State), ctypes.c_int64]
        header = (ROOT / "main/idle_yield.h").read_text()
        cls.max_busy_us = int(re.search(r"IDLE_YIELD_MAX_BUSY_US (\d+)", header).group(1))

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def run_loop(self, iteration_us, engine_sleep_ticks, duration_us=2 * WATCHDOG_US):
        """Model pollEvent() then an engine iteration; return forced sleeps and the
        longest stretch without any sleep."""
        state = State(0)
        now = 0
        last_sleep = 0
        forced = 0
        longest = 0
        while now < duration_us:
            if self.lib.idle_yield_due(ctypes.byref(state), now):  # pollEvent()
                longest = max(longest, now - last_sleep)
                now += TICK_US
                self.lib.idle_yield_slept(ctypes.byref(state), now)
                last_sleep = now
                forced += 1
            now += iteration_us
            if engine_sleep_ticks:  # engine's own delayMillis()
                longest = max(longest, now - last_sleep)
                now += engine_sleep_ticks * TICK_US
                self.lib.idle_yield_slept(ctypes.byref(state), now)
                last_sleep = now
        return forced, max(longest, now - last_sleep)

    def test_busy_dialogue_loop_sleeps_well_inside_the_watchdog(self):
        # processDialogue(): poll + rate-limited updateScreen, ~50 us per pass.
        forced, longest = self.run_loop(iteration_us=50, engine_sleep_ticks=0)
        self.assertGreater(forced, 0)
        self.assertLessEqual(longest, self.max_busy_us + 50)
        self.assertLess(longest, WATCHDOG_US // 10)

    def test_paced_gameplay_loop_gets_no_extra_sleeps(self):
        # Main loop: ~20 ms of work, then the engine's own one-tick delay.
        forced, _ = self.run_loop(iteration_us=20000, engine_sleep_ticks=1)
        self.assertEqual(forced, 0)

    def test_slow_present_loop_without_sleep_is_bounded(self):
        # Crossfade-style redraws: ~110 ms presents and no engine sleep.
        forced, longest = self.run_loop(iteration_us=110000, engine_sleep_ticks=0)
        self.assertGreater(forced, 0)
        self.assertLessEqual(longest, self.max_busy_us + 110000)


if __name__ == "__main__":
    unittest.main()
