# SPDX-License-Identifier: GPL-3.0-or-later
"""Check selector last-save records in ``main/resume_state.c`` (#71).

The production C file is compiled as a host shared library. The tests cover
save-name, game-id and path validation, slot parsing, legacy single-line
records, and that record writes replace the previous record only through
``save_storage_write_file`` (#83), skip unchanged writes, and reject malformed
record contents. They also cover per-game record files with the legacy
fallback, tolerance of the #71 v2 ``attempt=1`` line and the tap decision
(``resume_decide``) for every record, autosave and save state (#71).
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


USABLE = ctypes.CFUNCTYPE(ctypes.c_bool, ctypes.c_char_p, ctypes.c_int, ctypes.c_void_p)
(LOAD_RECORD, LOAD_AUTOSAVE, START_NO_SAVE, START_UNUSABLE) = range(4)


EOB1 = "/sdcard/games/EOB"


class ResumeStateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        library = Path(cls.temp.name) / "resume_state.so"
        # Records live on the card; save_storage only writes below its roots.
        cls.card = Path(cls.temp.name) / "sdcard"
        cls.records = cls.card / "beholder" / "saves"
        cls.records.mkdir(parents=True)
        subprocess.run([shutil.which("cc") or "cc", "-std=c11", "-D_POSIX_C_SOURCE=200809L",
                        "-Wall", "-Wextra", "-Werror", "-shared", "-fPIC",
                        f'-DSAVE_STORAGE_SD_MOUNT="{cls.card}"',
                        f'-DSAVE_STORAGE_INTERNAL_ROOT="{cls.temp.name}/scummvm-data"',
                        str(ROOT / "main/resume_state.c"), str(ROOT / "main/save_storage.c"),
                        "-o", str(library)],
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
        lib.resume_record_file.argtypes = [ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p,
                                           ctypes.c_char_p]
        lib.resume_record_file.restype = ctypes.c_bool
        lib.resume_record_load.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_char_p,
                                           ctypes.POINTER(Record)]
        lib.resume_record_load.restype = ctypes.c_bool
        lib.resume_decide.argtypes = [ctypes.POINTER(Record), ctypes.c_char_p, ctypes.c_char_p,
                                      USABLE, ctypes.c_void_p, ctypes.POINTER(ctypes.c_int)]
        lib.resume_decide.restype = ctypes.c_int
        lib.resume_decision_name.argtypes = [ctypes.c_int]
        lib.resume_decision_name.restype = ctypes.c_char_p
        cls.lib = lib

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory(dir=self.records)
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

    def write(self, name, game="eob", path=EOB1, file=None):
        record = Record(game.encode(), path.encode(), name.encode())
        target = str(file or self.marker).encode()
        return self.lib.resume_record_write(target, ctypes.byref(record))

    def load(self, game, legacy=True):
        record = Record()
        ok = self.lib.resume_record_load(self.dir.name.encode(),
                                         str(self.marker).encode() if legacy else None,
                                         game.encode(), ctypes.byref(record))
        return (record.game.decode(), record.save.decode()) if ok else None

    def decide(self, game="eob", record=("eob", "eob.003"), autosave="eob.999",
               usable=("eob.003", "eob.999")):
        calls = []

        def check(name, slot, _context):
            calls.append((name.decode(), slot))
            return name.decode() in usable

        callback = USABLE(check)
        slot = ctypes.c_int(-1)
        value = Record(record[0].encode(), EOB1.encode(), record[1].encode()) if record else None
        decision = self.lib.resume_decide(ctypes.byref(value) if value else None, game.encode(),
                                          autosave.encode() if autosave else None, callback,
                                          None, ctypes.byref(slot))
        return decision, slot.value, calls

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

    def test_records_outside_the_save_folder_are_not_written(self):
        outside = Path(self.temp.name) / "resume-eob"
        self.assertEqual(self.write("eob.001", file=outside), ERROR)
        self.assertFalse(outside.exists())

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
                        b"game=eob\npath=/x\nsave=eob.1\nextra=1\n",
                        b"game=eob\npath=/x\nsave=eob.1\nattempt=0\n",
                        b"game=eob\npath=/x\nsave=eob.1\nattempt=1",
                        b"game=eob\npath=/x\nsave=eob.1\nattempt=1\nmore=1\n"):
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

    def test_v2_attempt_line_is_read_and_dropped_on_write(self):
        self.marker.write_bytes(f"game=eob\npath={EOB1}\nsave=eob.999\nattempt=1\n".encode())
        self.assertEqual(self.record(), ("eob", EOB1, "eob.999"))
        self.assertEqual(self.write("eob.999"), WRITTEN)
        self.assertEqual(self.marker.read_text(), f"game=eob\npath={EOB1}\nsave=eob.999\n")

    def test_record_file_is_per_game(self):
        out = ctypes.create_string_buffer(64)
        self.assertTrue(self.lib.resume_record_file(out, 64, b"/scummvm-data", b"eob2"))
        self.assertEqual(out.value, b"/scummvm-data/resume-eob2")
        self.assertFalse(self.lib.resume_record_file(out, 64, b"/d", b"../x"))
        self.assertFalse(self.lib.resume_record_file(out, 8, b"/scummvm-data", b"eob"))

    def test_load_prefers_the_game_record_and_falls_back_to_legacy(self):
        self.assertIsNone(self.load("eob"))
        self.assertEqual(self.write("eob.004"), WRITTEN)  # legacy resume-save
        self.assertEqual(self.load("eob"), ("eob", "eob.004"))
        # The legacy record is returned whatever game it names; resume_decide
        # ignores it for another game.
        self.assertEqual(self.load("eob2"), ("eob", "eob.004"))
        self.assertIsNone(self.load("eob", legacy=False))
        own = Path(self.dir.name) / "resume-eob"
        self.assertEqual(self.write("eob.999", file=own), WRITTEN)
        self.assertEqual(self.load("eob"), ("eob", "eob.999"))
        # A corrupt per-game record does not fall back to an older legacy one.
        own.write_bytes(b"bad name\n")
        self.assertIsNone(self.load("eob"))
        self.assertTrue(self.marker.exists())

    def test_decision_matrix(self):
        # The last written save wins, manual or autosave, any slot.
        self.assertEqual(self.decide(), (LOAD_RECORD, 3, [("eob.003", 3)]))
        self.assertEqual(self.decide(record=("eob", "eob.999"))[:2], (LOAD_RECORD, 999))
        self.assertEqual(self.decide(game="eob2", record=("eob2", "eob2.001"), autosave=None,
                                     usable=("eob2.001",))[:2], (LOAD_RECORD, 1))
        # A recorded save that is missing, unreadable or another target's is
        # reported (title + notice), not silently replaced by the autosave.
        self.assertEqual(self.decide(usable=("eob.999",))[:2], (START_UNUSABLE, -1))
        self.assertEqual(self.decide(record=("eob", "eob.bad"))[:2], (START_UNUSABLE, -1))
        # Migration: no record, a #68/v2 "title" marker or a legacy record for
        # another game falls back to the game's existing autosave.
        for record in (None, ("eob", "title")):
            self.assertEqual(self.decide(record=record)[:2], (LOAD_AUTOSAVE, 999), record)
        self.assertEqual(self.decide(game="eob2", record=("eob", "eob.003"),
                                     autosave="eob2.999", usable=("eob2.999",))[:3],
                         (LOAD_AUTOSAVE, 999, [("eob2.999", 999)]))
        # No save at all: start normally.
        self.assertEqual(self.decide(record=None, autosave=None)[:3], (START_NO_SAVE, -1, []))
        self.assertEqual(self.decide(record=None, usable=())[:2], (START_NO_SAVE, -1))
        for decision in range(4):
            self.assertTrue(self.lib.resume_decision_name(decision))


if __name__ == "__main__":
    unittest.main()
