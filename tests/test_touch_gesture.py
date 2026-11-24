# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the production touch state machine without ESP-IDF or hardware."""

import ctypes
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHORD = int(re.search(r"TOUCH_CHORD_MS = (\d+)",
                      (ROOT / "main/touch_gesture.h").read_text()).group(1))


class Contact(ctypes.Structure):
    _fields_ = [("id", ctypes.c_uint8), ("x", ctypes.c_uint16), ("y", ctypes.c_uint16)]


class Mouse(ctypes.Structure):
    _fields_ = [("action", ctypes.c_uint8), ("button", ctypes.c_uint8),
                ("x", ctypes.c_uint16), ("y", ctypes.c_uint16)]


class Gesture(ctypes.Structure):
    _fields_ = [("phase", ctypes.c_uint8), ("primary_id", ctypes.c_uint8),
                ("start_x", ctypes.c_uint16), ("start_y", ctypes.c_uint16),
                ("last_x", ctypes.c_uint16), ("last_y", ctypes.c_uint16),
                ("started", ctypes.c_uint32)]


class TouchGestureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        library = Path(cls.temp.name) / "touch.so"
        subprocess.run([shutil.which("cc") or "cc", "-std=c11", "-Wall", "-Wextra",
                        "-Werror", "-shared", "-fPIC", str(ROOT / "main/touch_gesture.c"),
                        "-o", str(library)], check=True)
        cls.lib = ctypes.CDLL(str(library))
        cls.lib.touch_gesture_update.argtypes = [
            ctypes.POINTER(Gesture), ctypes.POINTER(Contact), ctypes.c_size_t,
            ctypes.c_uint32, ctypes.POINTER(Mouse),
        ]
        cls.lib.touch_gesture_update.restype = ctypes.c_size_t

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def setUp(self):
        self.state = Gesture()

    def update(self, now, *contacts):
        output = (Mouse * 2)()
        points = (Contact * len(contacts))(*(Contact(*p) for p in contacts))
        n = self.lib.touch_gesture_update(ctypes.byref(self.state), points, len(points),
                                          now, output)
        self.assertLessEqual(n, 2)
        return [(e.action, e.button, e.x, e.y) for e in output[:n]]

    def test_quick_single_taps_and_jitter_remain_left_clicks(self):
        self.assertEqual(self.update(0, (7, 100, 200)), [])
        self.assertEqual(self.update(20, (7, 103, 204)), [])
        self.assertEqual(self.update(60), [(0, 0, 100, 200), (2, 0, 103, 204)])
        self.assertEqual(self.update(80, (7, 100, 200)), [])
        self.assertEqual(self.update(100), [(0, 0, 100, 200), (2, 0, 100, 200)])
        self.assertEqual(self.update(120), [])

    def test_chord_attacks_immediately_at_first_contact_not_midpoint(self):
        self.assertEqual(self.update(0, (7, 600, 100)), [])
        self.assertEqual(self.update(40, (3, 100, 400), (7, 602, 101)),
                         [(0, 1, 600, 100), (2, 1, 600, 100)])
        self.assertEqual(self.update(60, (3, 100, 400)), [])
        self.assertEqual(self.update(80, (3, 110, 410), (1, 300, 300)), [])
        self.assertEqual(self.update(100), [])
        self.assertEqual(self.update(120, (9, 650, 200), (1, 300, 300)),
                         [(0, 1, 650, 200), (2, 1, 650, 200)])
        self.assertEqual(self.update(140), [])

    def test_hold_commits_left_at_deadline_and_ignores_late_second_finger(self):
        self.update(0, (7, 100, 200))
        self.assertEqual(self.update(CHORD - 1, (7, 100, 200)), [])
        self.assertEqual(self.update(CHORD, (7, 100, 200)), [(0, 0, 100, 200)])
        self.assertEqual(self.update(CHORD + 20, (3, 400, 400), (7, 100, 200)), [])
        self.assertEqual(self.update(CHORD + 40, (3, 400, 400)), [(2, 0, 100, 200)])
        self.assertEqual(self.update(CHORD + 60, (3, 410, 410)), [])
        self.assertEqual(self.update(CHORD + 80), [])

    def test_second_finger_at_deadline_is_not_an_attack(self):
        self.update(0, (7, 100, 200))
        self.assertEqual(self.update(CHORD, (7, 100, 200), (3, 400, 400)),
                         [(0, 0, 100, 200)])
        self.assertEqual(self.update(CHORD + 20), [(2, 0, 100, 200)])

    def test_drag_commits_left_without_waiting_and_keeps_primary_tracking(self):
        self.update(0, (7, 100, 200))
        self.assertEqual(self.update(20, (7, 112, 200)), [])
        self.assertEqual(self.update(40, (7, 113, 200)),
                         [(0, 0, 100, 200), (1, 0, 113, 200)])
        self.assertEqual(self.update(60, (3, 400, 400), (7, 120, 210)),
                         [(1, 0, 120, 210)])
        self.assertEqual(self.update(80), [(2, 0, 120, 210)])

    def test_drag_wins_over_new_second_contact(self):
        self.update(0, (7, 100, 200))
        self.assertEqual(self.update(20, (7, 109, 209), (3, 400, 400)),
                         [(0, 0, 100, 200), (1, 0, 109, 209)])
        self.assertEqual(self.update(40), [(2, 0, 109, 209)])

    def test_primary_replacement_does_not_jump_or_start_a_new_click(self):
        self.update(0, (7, 100, 200))
        self.assertEqual(self.update(20, (3, 400, 400)),
                         [(0, 0, 100, 200), (2, 0, 100, 200)])
        self.assertEqual(self.update(40, (3, 410, 410)), [])
        self.assertEqual(self.update(60), [])

    def test_late_release_and_millisecond_wrap_balance_left_events(self):
        self.update(0xfffffff0, (7, 100, 200))
        self.assertEqual(self.update(0x10, (7, 100, 200), (3, 400, 400)),
                         [(0, 1, 100, 200), (2, 1, 100, 200)])
        self.update(0x20)
        self.update(0xfffffff0, (7, 100, 200))
        self.assertEqual(self.update(0x100), [(0, 0, 100, 200), (2, 0, 100, 200)])


if __name__ == "__main__":
    unittest.main()
