# SPDX-License-Identifier: GPL-3.0-or-later
"""Check save storage on the card in ``main/save_storage.c`` (#83).

The production C file is compiled as a host shared library twice: once with
the firmware's roots to check the write policy, and once with temporary
roots and a FAT-like ``rename``/``unlink``/``fsync`` shim. The shim refuses to
rename over an existing file, as FatFS does, and can simulate a power cut
after any number of filesystem steps. The tests cover the write policy,
replacing a save while keeping a backup, recovery after a power cut at every
step, removal of companions, and the one-time copy of internal saves and
selector records to the card without overwriting anything there.
"""

import ctypes
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

SHIM = r"""
#include <errno.h>
#include <stdio.h>
#include <sys/stat.h>
#include <unistd.h>
#undef rename
#undef unlink
#undef fsync
int rename(const char *, const char *);
int unlink(const char *);
int fsync(int);

int shim_steps_left = -1;
int shim_steps;

static int step(void)
{
    ++shim_steps;
    if (shim_steps_left == 0) {
        errno = EIO;
        return -1;
    }
    if (shim_steps_left > 0) --shim_steps_left;
    return 0;
}

int fat_rename(const char *from, const char *to)
{
    struct stat info;
    if (step()) return -1;
    if (stat(to, &info) == 0) {
        errno = EEXIST;
        return -1;
    }
    return rename(from, to);
}

int fat_unlink(const char *path)
{
    return step() ? -1 : unlink(path);
}

int fat_fsync(int fd)
{
    return step() ? -1 : fsync(fd);
}
"""

DONE, ALREADY_DONE, INCOMPLETE, NO_CARD = range(4)


class Migration(ctypes.Structure):
    _fields_ = [("copied", ctypes.c_uint), ("kept", ctypes.c_uint), ("failed", ctypes.c_uint)]


def build(out, defines, sources):
    subprocess.run([shutil.which("cc") or "cc", "-std=c11", "-D_DEFAULT_SOURCE",
                    "-Wall", "-Wextra", "-Werror", "-shared", "-fPIC", *defines,
                    *[str(s) for s in sources], "-o", str(out)], check=True)
    lib = ctypes.CDLL(str(out))
    for name in ("save_storage_write_allowed", "save_storage_on_card"):
        getattr(lib, name).argtypes = [ctypes.c_char_p]
        getattr(lib, name).restype = ctypes.c_bool
    for name in ("save_storage_commit", "save_storage_remove", "save_storage_recover",
                 "save_storage_prepare"):
        getattr(lib, name).argtypes = [ctypes.c_char_p]
        getattr(lib, name).restype = ctypes.c_int
    lib.save_storage_write_file.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_size_t]
    lib.save_storage_write_file.restype = ctypes.c_int
    lib.save_storage_copy_file.argtypes = [ctypes.c_char_p, ctypes.c_char_p]
    lib.save_storage_copy_file.restype = ctypes.c_int
    lib.save_storage_migrate.argtypes = [ctypes.c_char_p] * 4 + [ctypes.POINTER(Migration)]
    lib.save_storage_migrate.restype = ctypes.c_int
    return lib


class SaveStorageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        base = Path(cls.temp.name)
        cls.policy = build(base / "policy.so", [], [ROOT / "main/save_storage.c"])
        cls.card = base / "sdcard"
        cls.internal = base / "scummvm-data"
        shim = base / "shim.c"
        shim.write_text(SHIM)
        cls.lib = build(base / "storage.so",
                        [f'-DSAVE_STORAGE_SD_MOUNT="{cls.card}"',
                         f'-DSAVE_STORAGE_INTERNAL_ROOT="{cls.internal}"',
                         "-Drename=fat_rename", "-Dunlink=fat_unlink", "-Dfsync=fat_fsync"],
                        [ROOT / "main/save_storage.c", shim])
        cls.steps_left = ctypes.c_int.in_dll(cls.lib, "shim_steps_left")
        cls.steps = ctypes.c_int.in_dll(cls.lib, "shim_steps")

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def setUp(self):
        for path in (self.card, self.internal):
            shutil.rmtree(path, ignore_errors=True)
            path.mkdir()
        (self.card / "games").mkdir()
        self.saves = self.card / "beholder" / "saves"
        self.steps_left.value = -1

    def tearDown(self):
        self.steps_left.value = -1

    def write(self, path, data):
        return self.lib.save_storage_write_file(str(path).encode(), data, len(data))

    def leftovers(self):
        return sorted(p.name for p in self.saves.iterdir()
                      if p.suffix in (".tmp", ".new"))

    def test_policy_allows_only_the_beholder_folder_and_internal_data(self):
        allowed = self.policy.save_storage_write_allowed
        for path in (b"/sdcard/beholder", b"/sdcard/beholder/saves/eob.003",
                     b"/sdcard/beholder/saves/resume-eob2", b"/scummvm-data/scummvm.ini",
                     b"/scummvm-data/saves/eob.000"):
            self.assertTrue(allowed(path), path)
        for path in (b"/sdcard", b"/sdcard/", b"/sdcard/games/EOB/EOBDATA.SAV",
                     b"/sdcard/beholderx/a", b"/sdcard/BEHOLDER/saves/eob.000",
                     b"/sdcard/beholder/../games/x", b"/sdcard/beholder/./x",
                     b"/sdcard/beholder//x", b"sdcard/beholder/x", b"/scummvm-datax",
                     b"/sdcard/beholder/" + b"a" * 300, b""):
            self.assertFalse(allowed(path), path)
        self.assertTrue(self.policy.save_storage_on_card(b"/sdcard/games/x"))
        self.assertFalse(self.policy.save_storage_on_card(b"/scummvm-data/saves/eob.000"))

    def test_prepare_creates_the_folder_and_refuses_other_places(self):
        self.assertEqual(self.lib.save_storage_prepare(str(self.saves).encode()), 0)
        self.assertTrue(self.saves.is_dir())
        self.assertEqual(self.lib.save_storage_prepare(str(self.saves).encode()), 0)
        self.assertEqual(self.lib.save_storage_prepare(str(self.card / "games/x").encode()), -1)
        self.assertFalse((self.card / "games/x").exists())

    def test_writes_outside_the_beholder_folder_are_refused(self):
        game = self.card / "games" / "EOBDATA.SAV"
        game.write_bytes(b"original")
        self.assertEqual(self.write(game, b"changed"), -1)
        self.assertEqual(self.lib.save_storage_remove(str(game).encode()), -1)
        self.assertEqual(self.lib.save_storage_copy_file(str(game).encode(),
                                                         str(self.card / "x").encode()), -1)
        self.assertEqual(game.read_bytes(), b"original")
        self.assertEqual(sorted(p.name for p in (self.card / "games").iterdir()),
                         ["EOBDATA.SAV"])

    def test_replacing_a_save_keeps_the_previous_version_as_backup(self):
        self.lib.save_storage_prepare(str(self.saves).encode())
        save = self.saves / "eob.003"
        self.assertEqual(self.write(save, b"one"), 0)
        self.assertFalse(Path(f"{save}.bak").exists())
        self.assertEqual(self.write(save, b"two"), 0)
        self.assertEqual(save.read_bytes(), b"two")
        self.assertEqual(Path(f"{save}.bak").read_bytes(), b"one")
        self.assertEqual(self.write(save, b"three"), 0)
        self.assertEqual(save.read_bytes(), b"three")
        self.assertEqual(Path(f"{save}.bak").read_bytes(), b"two")
        self.assertEqual(self.leftovers(), [])

    def test_power_cut_at_every_step_keeps_a_whole_save(self):
        self.lib.save_storage_prepare(str(self.saves).encode())
        save = self.saves / "eob2.999"
        self.assertEqual(self.write(save, b"old"), 0)
        self.steps.value = 0
        self.assertEqual(self.write(save, b"new"), 0)
        total = self.steps.value
        self.assertGreaterEqual(total, 5)
        for cut in range(total):
            with self.subTest(cut=cut):
                for path in self.saves.iterdir():
                    path.unlink()
                self.assertEqual(self.write(save, b"old"), 0)
                self.steps.value = 0
                self.steps_left.value = cut
                self.assertEqual(self.write(save, b"new"), -1)
                self.steps_left.value = -1
                self.lib.save_storage_recover(str(self.saves).encode())
                # The newest complete version wins once it reached ".new".
                self.assertIn(save.read_bytes(), (b"old", b"new"))
                self.assertEqual(self.leftovers(), [])
                self.assertEqual(self.write(save, b"next"), 0)
                self.assertEqual(save.read_bytes(), b"next")

    def test_recovery_publishes_complete_and_drops_incomplete_writes(self):
        self.lib.save_storage_prepare(str(self.saves).encode())
        (self.saves / "eob.001").write_bytes(b"old")
        (self.saves / "eob.001.new").write_bytes(b"complete")
        (self.saves / "eob.002.new").write_bytes(b"first")
        (self.saves / "eob.004").write_bytes(b"kept")
        (self.saves / "eob.004.tmp").write_bytes(b"part")
        # A deleted save's backup is not resurrected.
        (self.saves / "eob.005.bak").write_bytes(b"deleted")
        self.assertEqual(self.lib.save_storage_recover(str(self.saves).encode()), 3)
        self.assertEqual((self.saves / "eob.001").read_bytes(), b"complete")
        self.assertEqual((self.saves / "eob.001.bak").read_bytes(), b"old")
        self.assertEqual((self.saves / "eob.002").read_bytes(), b"first")
        self.assertEqual((self.saves / "eob.004").read_bytes(), b"kept")
        self.assertFalse((self.saves / "eob.005").exists())
        self.assertEqual(self.leftovers(), [])
        self.assertEqual(self.lib.save_storage_recover(str(self.card / "missing").encode()), -1)

    def test_remove_deletes_the_save_and_its_companions(self):
        self.lib.save_storage_prepare(str(self.saves).encode())
        save = self.saves / "eob.007"
        self.write(save, b"a")
        self.write(save, b"b")
        Path(f"{save}.tmp").write_bytes(b"c")
        self.assertEqual(self.lib.save_storage_remove(str(save).encode()), 0)
        self.assertEqual(list(self.saves.iterdir()), [])
        self.assertEqual(self.lib.save_storage_remove(str(save).encode()), 0)

    def legacy(self):
        saves = self.internal / "saves"
        saves.mkdir()
        (saves / "eob.000").write_bytes(b"flash eob 0")
        (saves / "eob.999").write_bytes(b"flash autosave")
        (saves / "eob2.003").write_bytes(b"flash eob2 3")
        (saves / "eob.fin").write_bytes(b"flash final")
        (saves / "eob.004.tmp").write_bytes(b"partial")
        (self.internal / "resume-eob").write_text("game=eob\npath=/sdcard/games/EOB\nsave=eob.999\n")
        (self.internal / "resume-eob2.tmp").write_text("partial")
        (self.internal / "resume-save").write_text("eob.000\n")
        (self.internal / "scummvm.ini").write_text("[scummvm]\n")

    def migrate(self):
        counts = Migration()
        result = self.lib.save_storage_migrate(
            str(self.internal / "saves").encode(), str(self.internal).encode(),
            str(self.saves).encode(), str(self.internal / "saves-moved-to-sd").encode(),
            ctypes.byref(counts))
        return result, (counts.copied, counts.kept, counts.failed)

    def test_migration_copies_once_without_overwriting_the_card(self):
        self.legacy()
        self.saves.mkdir(parents=True)
        (self.saves / "eob.000").write_bytes(b"card eob 0")
        self.assertEqual(self.migrate(), (DONE, (4, 1, 0)))
        self.assertEqual(sorted(p.name for p in self.saves.iterdir()),
                         ["eob.000", "eob.999", "eob.fin", "eob2.003", "resume-eob"])
        self.assertEqual((self.saves / "eob.000").read_bytes(), b"card eob 0")
        self.assertEqual((self.saves / "eob2.003").read_bytes(), b"flash eob2 3")
        self.assertIn("save=eob.999", (self.saves / "resume-eob").read_text())
        # Originals stay on internal flash.
        self.assertEqual((self.internal / "saves" / "eob.000").read_bytes(), b"flash eob 0")
        self.assertTrue((self.internal / "saves-moved-to-sd").exists())
        (self.saves / "eob2.003").unlink()
        self.assertEqual(self.migrate(), (ALREADY_DONE, (0, 0, 0)))
        self.assertFalse((self.saves / "eob2.003").exists())

    def test_migration_without_a_card_or_after_a_failure_is_retried(self):
        self.legacy()
        shutil.rmtree(self.card)
        self.assertEqual(self.migrate()[0], NO_CARD)
        self.assertFalse((self.internal / "saves-moved-to-sd").exists())
        self.assertFalse(self.card.exists())
        self.card.mkdir()
        self.lib.save_storage_prepare(str(self.saves).encode())
        self.steps_left.value = 2
        self.assertEqual(self.migrate()[0], INCOMPLETE)
        self.steps_left.value = -1
        self.assertFalse((self.internal / "saves-moved-to-sd").exists())
        self.lib.save_storage_recover(str(self.saves).encode())
        result, (copied, kept, failed) = self.migrate()
        self.assertEqual((result, copied + kept, failed), (DONE, 5, 0))

    def test_migration_with_nothing_to_copy_finishes(self):
        self.assertEqual(self.migrate(), (DONE, (0, 0, 0)))
        self.assertTrue(self.saves.is_dir())


if __name__ == "__main__":
    unittest.main()
