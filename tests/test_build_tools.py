# SPDX-License-Identifier: GPL-3.0-or-later
import tempfile
import unittest
from pathlib import Path
from argparse import Namespace
from unittest.mock import patch

from tools.host_device import command_flash
from tools.write_manifest import (
    flash_offsets,
    scummvm_source_tree_sha256,
    source_tree_sha256,
)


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

    def test_vendor_hash_includes_nested_build_files_and_tracks_modes_and_symlinks(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            vendor = root / "third_party" / "scummvm"
            nested_build = vendor / "backends" / "platform" / "openpandora" / "build"
            nested_build.mkdir(parents=True)
            source = nested_build / "script.sh"
            source.write_text("#!/bin/sh\n", encoding="utf-8")
            alias = vendor / "build-script"
            alias.symlink_to(source.relative_to(vendor))
            with patch("tools.write_manifest.ROOT", root):
                initial = scummvm_source_tree_sha256()
                source.chmod(0o755)
                self.assertNotEqual(scummvm_source_tree_sha256(), initial)
                executable = scummvm_source_tree_sha256()
                source.write_text("#!/bin/sh\necho changed\n", encoding="utf-8")
                self.assertNotEqual(scummvm_source_tree_sha256(), executable)
                content_changed = scummvm_source_tree_sha256()
                alias.unlink()
                alias.symlink_to("different-target")
                self.assertNotEqual(scummvm_source_tree_sha256(), content_changed)


if __name__ == "__main__":
    unittest.main()
