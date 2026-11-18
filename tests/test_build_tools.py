# SPDX-License-Identifier: GPL-3.0-or-later
import tempfile
import unittest
from pathlib import Path
from argparse import Namespace

from tools.host_device import command_flash
from tools.write_manifest import flash_offsets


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


if __name__ == "__main__":
    unittest.main()
