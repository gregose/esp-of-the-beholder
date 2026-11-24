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
                ("last_x", ctypes.c_uint16), ("last_y", ctypes.c_uint16)]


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

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def setUp(self):
        self.state = Gesture()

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


if __name__ == "__main__":
    unittest.main()
