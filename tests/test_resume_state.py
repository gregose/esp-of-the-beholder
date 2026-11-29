# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the resume-on-boot marker helpers in ``main/resume_state.c`` (#68).

The production C file is compiled as a host shared library. The tests cover
save-name validation and slot parsing, and that marker writes replace the
previous marker only through a completed ``<path>.tmp`` + rename, skip
unchanged writes, and reject malformed marker contents.
"""

import ctypes
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

UNCHANGED, WRITTEN, ERROR = 0, 1, -1


class ResumeStateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        library = Path(cls.temp.name) / "resume_state.so"
        subprocess.run([shutil.which("cc") or "cc", "-std=c11", "-D_POSIX_C_SOURCE=200809L",
                        "-Wall", "-Wextra", "-Werror", "-shared", "-fPIC",
                        str(ROOT / "main/resume_state.c"), "-o", str(library)],
                       check=True)
        lib = ctypes.CDLL(str(library))
        lib.resume_name_valid.argtypes = [ctypes.c_char_p]
        lib.resume_name_valid.restype = ctypes.c_bool
        lib.resume_slot_from_name.argtypes = [ctypes.c_char_p, ctypes.POINTER(ctypes.c_int)]
        lib.resume_slot_from_name.restype = ctypes.c_bool
        lib.resume_marker_read.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_size_t]
        lib.resume_marker_read.restype = ctypes.c_bool
        lib.resume_marker_write.argtypes = [ctypes.c_char_p, ctypes.c_char_p]
        lib.resume_marker_write.restype = ctypes.c_int
        lib.resume_marker_clear.argtypes = [ctypes.c_char_p]
        lib.resume_marker_clear.restype = ctypes.c_bool
        cls.lib = lib

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.marker = Path(self.dir.name) / "resume-save"

    def tearDown(self):
        self.dir.cleanup()

    def slot(self, name):
        value = ctypes.c_int(-7)
        ok = self.lib.resume_slot_from_name(name.encode(), ctypes.byref(value))
        return value.value if ok else None

    def read(self, size=64):
        buffer = ctypes.create_string_buffer(size)
        ok = self.lib.resume_marker_read(str(self.marker).encode(), buffer, size)
        return buffer.value.decode() if ok else None

    def write(self, name):
        return self.lib.resume_marker_write(str(self.marker).encode(), name.encode())

    def test_slot_parses_target_dot_digits(self):
        self.assertEqual(self.slot("eob.999"), 999)
        self.assertEqual(self.slot("eob.000"), 0)
        self.assertEqual(self.slot("kyra1-de.7"), 7)
        self.assertEqual(self.slot("eob2.0042"), 42)
        for bad in ("eob", ".999", "eob.", "eob.99999", "eob.9a9", "eob.999.tmp",
                    "../eob.001", "sub/eob.001", "eob .001", ""):
            self.assertIsNone(self.slot(bad), bad)

    def test_names_must_be_plain_file_names(self):
        self.assertTrue(self.lib.resume_name_valid(b"eob.999"))
        for bad in (b"", b".", b"..", b"a/b", b"a\nb", b"x" * 64):
            self.assertFalse(self.lib.resume_name_valid(bad), bad)
        self.assertTrue(self.lib.resume_name_valid(b"x" * 63))

    def test_write_read_replace_and_clear(self):
        self.assertIsNone(self.read())
        self.assertEqual(self.write("eob.999"), WRITTEN)
        self.assertEqual(self.marker.read_text(), "eob.999\n")
        self.assertEqual(self.read(), "eob.999")
        self.assertEqual(self.write("eob.003"), WRITTEN)
        self.assertEqual(self.read(), "eob.003")
        self.assertFalse(Path(str(self.marker) + ".tmp").exists())
        self.assertTrue(self.lib.resume_marker_clear(str(self.marker).encode()))
        self.assertFalse(self.marker.exists())
        self.assertTrue(self.lib.resume_marker_clear(str(self.marker).encode()))
        self.assertIsNone(self.read())

    def test_title_marker_round_trips_and_is_never_a_save_slot(self):
        self.assertEqual(self.write("eob.999"), WRITTEN)
        self.assertEqual(self.write("title"), WRITTEN)
        self.assertEqual(self.read(), "title")
        self.assertIsNone(self.slot("title"))

    def test_unchanged_write_does_not_touch_the_file(self):
        self.assertEqual(self.write("eob.999"), WRITTEN)
        os.utime(self.marker, (1, 1))
        self.assertEqual(self.write("eob.999"), UNCHANGED)
        self.assertEqual(self.marker.stat().st_mtime, 1)

    def test_invalid_name_is_rejected_and_old_marker_kept(self):
        self.assertEqual(self.write("eob.001"), WRITTEN)
        self.assertEqual(self.write("../escape"), ERROR)
        self.assertEqual(self.read(), "eob.001")

    def test_interrupted_write_leaves_previous_marker(self):
        self.assertEqual(self.write("eob.999"), WRITTEN)
        # A power cut after the temp file was written but before rename.
        Path(str(self.marker) + ".tmp").write_text("eob.0")
        self.assertEqual(self.read(), "eob.999")
        self.assertEqual(self.write("eob.002"), WRITTEN)
        self.assertEqual(self.read(), "eob.002")
        self.assertFalse(Path(str(self.marker) + ".tmp").exists())

    def test_failed_write_keeps_previous_marker(self):
        self.assertEqual(self.write("eob.999"), WRITTEN)
        # A directory where the temp file belongs makes open() fail.
        Path(str(self.marker) + ".tmp").mkdir()
        self.assertEqual(self.write("eob.001"), ERROR)
        self.assertEqual(self.read(), "eob.999")

    def test_malformed_marker_is_ignored(self):
        for content in (b"", b"\n", b"../x\n", b"eob.999\x00junk", b"a" * 200, b"bad name\n"):
            self.marker.write_bytes(content)
            self.assertIsNone(self.read(), content)
        self.marker.write_bytes(b"eob.999\r\n")
        self.assertEqual(self.read(), "eob.999")

    def test_small_output_buffer_is_rejected(self):
        self.assertEqual(self.write("eob.999"), WRITTEN)
        self.assertIsNone(self.read(size=7))
        self.assertEqual(self.read(size=8), "eob.999")


if __name__ == "__main__":
    unittest.main()
