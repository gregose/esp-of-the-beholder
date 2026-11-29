# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the resume-on-boot record helpers in ``main/resume_state.c`` (#68, #71).

The production C file is compiled as a host shared library. The tests cover
save-name, game-id and path validation, slot parsing, legacy single-line
records, and that record writes replace the previous record only through a
completed ``<path>.tmp`` + rename, skip unchanged writes, and reject malformed
record contents.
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


class Record(ctypes.Structure):
    _fields_ = [("game", ctypes.c_char * 16), ("path", ctypes.c_char * 160),
                ("save", ctypes.c_char * 64)]


EOB1 = "/sdcard/games/EOB"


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
        for name in ("resume_game_valid", "resume_path_valid"):
            getattr(lib, name).argtypes = [ctypes.c_char_p]
            getattr(lib, name).restype = ctypes.c_bool
        lib.resume_record_read.argtypes = [ctypes.c_char_p, ctypes.POINTER(Record)]
        lib.resume_record_read.restype = ctypes.c_bool
        lib.resume_record_write.argtypes = [ctypes.c_char_p, ctypes.POINTER(Record)]
        lib.resume_record_write.restype = ctypes.c_int
        lib.resume_record_clear.argtypes = [ctypes.c_char_p]
        lib.resume_record_clear.restype = ctypes.c_bool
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

    def record(self):
        record = Record()
        if not self.lib.resume_record_read(str(self.marker).encode(), ctypes.byref(record)):
            return None
        return record.game.decode(), record.path.decode(), record.save.decode()

    def read(self):
        record = self.record()
        return record[2] if record else None

    def write(self, name, game="eob", path=EOB1):
        record = Record(game.encode(), path.encode(), name.encode())
        return self.lib.resume_record_write(str(self.marker).encode(), ctypes.byref(record))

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
        self.assertEqual(self.marker.read_text(), f"game=eob\npath={EOB1}\nsave=eob.999\n")
        self.assertEqual(self.read(), "eob.999")
        self.assertEqual(self.write("eob.003"), WRITTEN)
        self.assertEqual(self.read(), "eob.003")
        self.assertFalse(Path(str(self.marker) + ".tmp").exists())
        self.assertTrue(self.lib.resume_record_clear(str(self.marker).encode()))
        self.assertFalse(self.marker.exists())
        self.assertTrue(self.lib.resume_record_clear(str(self.marker).encode()))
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
        for content in (b"", b"\n", b"../x\n", b"eob.999\x00junk", b"a" * 400, b"bad name\n",
                        b"game=eob\npath=/x\n", b"game=eob\npath=/x\nsave=eob.1",
                        b"game=EOB\npath=/x\nsave=eob.1\n", b"game=eob\npath=x\nsave=eob.1\n",
                        b"game=eob\npath=/a/../b\nsave=eob.1\n",
                        b"game=eob\nsave=eob.1\npath=/x\n",
                        b"game=eob\npath=/x\nsave=eob.1\nextra=1\n"):
            self.marker.write_bytes(content)
            self.assertIsNone(self.read(), content)
        self.marker.write_bytes(b"eob.999\r\n")
        self.assertEqual(self.read(), "eob.999")

    def test_legacy_single_line_record_is_eob_without_a_path(self):
        self.marker.write_bytes(b"title\n")
        self.assertEqual(self.record(), ("eob", "", "title"))

    def test_game_and_path_round_trip(self):
        path = "/sdcard/games/Eye of the Beholder II"
        self.assertEqual(self.write("eob2.002", "eob2", path), WRITTEN)
        self.assertEqual(self.record(), ("eob2", path, "eob2.002"))
        self.assertEqual(self.write("eob2.002", "eob2", path), UNCHANGED)
        self.assertEqual(self.write("eob2.002", "eob", path), WRITTEN)
        self.assertEqual(self.write("title", "eob", ""), WRITTEN)
        self.assertEqual(self.record(), ("eob", "", "title"))

    def test_game_and_path_validation(self):
        self.assertTrue(self.lib.resume_game_valid(b"eob2"))
        for bad in (b"", b"EOB", b"eob-2", b"a" * 16, b"eob/2"):
            self.assertFalse(self.lib.resume_game_valid(bad), bad)
        for good in (b"", b"/", b"/sdcard/games/eob", b"/a b/.hidden/c.d"):
            self.assertTrue(self.lib.resume_path_valid(good), good)
        for bad in (b"games", b"/a/../b", b"/a/./b", b"/a/..", b"/a\nb", b"/" + b"a" * 159):
            self.assertFalse(self.lib.resume_path_valid(bad), bad)
        self.assertEqual(self.write("eob.1", "eob", "/a/../b"), ERROR)
        self.assertEqual(self.write("eob.1", "Bad", EOB1), ERROR)
        self.assertIsNone(self.read())


if __name__ == "__main__":
    unittest.main()
