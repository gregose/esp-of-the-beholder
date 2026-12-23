# SPDX-License-Identifier: GPL-3.0-or-later
import tempfile
import unittest
from pathlib import Path

from tools.package_installer import check_site


class SiteTests(unittest.TestCase):
    def test_reject_unexpected_files_links_and_local_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            index = root / "index.html"
            index.write_text("public")
            stray = root / "app.bin"
            stray.write_bytes(b"private")
            with self.assertRaises(ValueError):
                check_site(root, {"index.html"})
            stray.unlink()
            stray.symlink_to(index)
            with self.assertRaises(ValueError):
                check_site(root, {"index.html", "app.bin"})
            stray.unlink()
            index.write_text("/Users/example/private")
            with self.assertRaises(ValueError):
                check_site(root, {"index.html"})

