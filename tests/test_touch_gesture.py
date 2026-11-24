# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the production touch state machine without ESP-IDF or hardware."""

import ctypes
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOWN, MOVE, UP, LEFT = 0, 1, 2, 0


class Contact(ctypes.Structure):
    _fields_ = [("id", ctypes.c_uint8), ("x", ctypes.c_uint16), ("y", ctypes.c_uint16)]


class Mouse(ctypes.Structure):
    _fields_ = [("action", ctypes.c_uint8), ("button", ctypes.c_uint8),
                ("x", ctypes.c_uint16), ("y", ctypes.c_uint16)]


class Gesture(ctypes.Structure):
    _fields_ = [("phase", ctypes.c_uint8), ("primary_id", ctypes.c_uint8),
                ("last_x", ctypes.c_uint16), ("last_y", ctypes.c_uint16),
                ("mode", ctypes.c_uint32)]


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
            ctypes.POINTER(Mouse),
        ]
        cls.lib.touch_gesture_update.restype = ctypes.c_size_t
        cls.lib.touch_gesture_set_text_entry.argtypes = [ctypes.c_bool]

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def setUp(self):
        self.lib.touch_gesture_set_text_entry(False)
        self.state = Gesture(mode=self.lib.touch_gesture_mode())

    def update(self, *contacts):
        output = Mouse()
        points = (Contact * len(contacts))(*(Contact(*p) for p in contacts))
        n = self.lib.touch_gesture_update(ctypes.byref(self.state), points, len(points),
                                          ctypes.byref(output))
        self.assertLessEqual(n, 1)
        return [(output.action, output.button, output.x, output.y)] if n else []

    def test_first_contact_presses_left_immediately_and_releases_at_last_position(self):
        self.assertEqual(self.update((7, 100, 200)), [(DOWN, LEFT, 100, 200)])
        self.assertEqual(self.update((7, 100, 200)), [])
        self.assertEqual(self.update((7, 103, 204)), [(MOVE, LEFT, 103, 204)])
        self.assertEqual(self.update(), [(UP, LEFT, 103, 204)])
        self.assertEqual(self.update(), [])
        self.assertEqual(self.update((2, 50, 60)), [(DOWN, LEFT, 50, 60)])

    def test_extra_contacts_are_ignored_and_never_right_click(self):
        self.assertEqual(self.update((7, 600, 100), (3, 100, 400)), [(DOWN, LEFT, 600, 100)])
        self.assertEqual(self.update((3, 120, 420), (7, 600, 100)), [])
        self.assertEqual(self.update((7, 610, 105), (3, 130, 430)), [(MOVE, LEFT, 610, 105)])
        self.assertEqual(self.update((7, 610, 105)), [])
        self.assertEqual(self.update(), [(UP, LEFT, 610, 105)])

    def test_remaining_fingers_drain_before_a_new_press(self):
        self.update((7, 100, 200))
        self.assertEqual(self.update((3, 400, 400)), [(UP, LEFT, 100, 200)])
        self.assertEqual(self.update((3, 410, 410)), [])
        self.assertEqual(self.update((3, 410, 410), (9, 20, 30)), [])
        self.assertEqual(self.update(), [])
        self.assertEqual(self.update((9, 20, 30)), [(DOWN, LEFT, 20, 30)])

    def test_text_entry_overlap_keeps_primary_and_drains_secondary(self):
        self.lib.touch_gesture_set_text_entry(True)
        self.assertEqual(self.update((7, 100, 200)), [(DOWN, LEFT, 100, 200)])
        self.assertEqual(self.update((3, 400, 400), (7, 101, 201)), [(MOVE, LEFT, 101, 201)])
        self.assertEqual(self.update((3, 410, 410)), [(UP, LEFT, 101, 201)])
        self.assertEqual(self.update((3, 420, 420), (1, 300, 300)), [])
        self.assertEqual(self.update(), [])
        self.assertEqual(self.update((9, 650, 200)), [(DOWN, LEFT, 650, 200)])
        self.assertEqual(self.update(), [(UP, LEFT, 650, 200)])

    def test_entering_text_entry_releases_held_game_press_and_drains(self):
        self.assertEqual(self.update((7, 100, 200)), [(DOWN, LEFT, 100, 200)])
        self.lib.touch_gesture_set_text_entry(True)
        self.assertEqual(self.update((7, 105, 205), (3, 400, 400)), [(UP, LEFT, 105, 205)])
        self.assertEqual(self.update((3, 400, 400)), [])
        self.assertEqual(self.update(), [])
        self.assertEqual(self.update((8, 200, 300)), [(DOWN, LEFT, 200, 300)])

    def test_leaving_text_entry_releases_key_press_and_drains(self):
        self.lib.touch_gesture_set_text_entry(True)
        self.assertEqual(self.update((7, 100, 200)), [(DOWN, LEFT, 100, 200)])
        self.lib.touch_gesture_set_text_entry(False)
        self.assertEqual(self.update((7, 102, 203)), [(UP, LEFT, 102, 203)])
        self.assertEqual(self.update((7, 110, 210)), [])
        self.assertEqual(self.update(), [])
        self.assertEqual(self.update((9, 200, 100)), [(DOWN, LEFT, 200, 100)])

    def test_unobserved_mode_round_trip_still_releases_old_press(self):
        self.lib.touch_gesture_set_text_entry(True)
        self.assertEqual(self.update((7, 100, 200)), [(DOWN, LEFT, 100, 200)])
        self.lib.touch_gesture_set_text_entry(False)
        self.lib.touch_gesture_set_text_entry(True)
        self.assertEqual(self.update((7, 101, 201)), [(UP, LEFT, 101, 201)])
        self.assertEqual(self.update(), [])
        self.assertEqual(self.update((8, 200, 300)), [(DOWN, LEFT, 200, 300)])

    def test_mode_change_while_idle_or_draining_emits_nothing(self):
        self.update((7, 100, 200))
        self.assertEqual(self.update((3, 400, 400)), [(UP, LEFT, 100, 200)])
        self.lib.touch_gesture_set_text_entry(True)
        self.assertEqual(self.update((3, 400, 400)), [])
        self.assertEqual(self.update(), [])
        self.lib.touch_gesture_set_text_entry(False)
        self.assertEqual(self.update(), [])
        self.assertEqual(self.update((4, 1, 2)), [(DOWN, LEFT, 1, 2)])


if __name__ == "__main__":
    unittest.main()
