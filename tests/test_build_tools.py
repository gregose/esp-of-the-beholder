# SPDX-License-Identifier: GPL-3.0-or-later
import hashlib
import tempfile
import unittest
from pathlib import Path
from argparse import Namespace
from unittest.mock import patch

from tools.host_device import command_flash
from tools.scummvm_patches import patch_manifest
from tools.write_manifest import flash_offsets, source_tree_sha256


class BuildToolTests(unittest.TestCase):
    def test_flash_offsets_are_recorded(self):
        with tempfile.TemporaryDirectory() as temporary:
            flash_args = Path(temporary) / "flash_args"
            flash_args.write_text(
                "--flash-mode dio --flash-freq 80m --flash-size 16MB "
                "0x0 bootloader.bin 0x8000 partition-table.bin "
                "0x10000 app.bin\n",
                encoding="utf-8",
            )
            self.assertEqual(
                flash_offsets(flash_args),
                [
                    {"offset": "0x0", "image": "bootloader.bin"},
                    {"offset": "0x8000", "image": "partition-table.bin"},
                    {"offset": "0x10000", "image": "app.bin"},
                ],
            )

    def test_flash_requires_explicit_layout_write_confirmation(self):
        args = Namespace(confirm_layout_write=False)
        with self.assertRaisesRegex(RuntimeError, "user approves"):
            command_flash(args)

    def test_scummvm_patch_manifest_records_each_patch_hash(self):
        manifest = patch_manifest()
        self.assertEqual(
            [entry["file"] for entry in manifest["files"]],
            [
                "patches/scummvm/0001-esp32-kyra-build.patch",
                "patches/scummvm/0002-esp32-recursive-autodetect.patch",
                "patches/scummvm/0003-kyra-text-input-order.patch",
            ],
        )
        for entry in manifest["files"]:
            patch_path = Path(__file__).resolve().parents[1] / entry["file"]
            self.assertEqual(
                hashlib.sha256(patch_path.read_bytes()).hexdigest(),
                entry["sha256"],
            )
        self.assertEqual(len(manifest["sha256"]), 64)

    def test_local_game_files_are_excluded_from_source_tree_hash(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "tracked.txt").write_text("source", encoding="utf-8")
            with patch("tools.write_manifest.ROOT", root):
                source_hash = source_tree_sha256()
                game_copy = root / "local" / "games" / "sentinel"
                game_copy.parent.mkdir(parents=True)
                game_copy.write_bytes(b"inspection-only test data")
                self.assertEqual(source_tree_sha256(), source_hash)


if __name__ == "__main__":
    unittest.main()
