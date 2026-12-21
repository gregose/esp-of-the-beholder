# SPDX-License-Identifier: GPL-3.0-or-later
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.torchgate import check_site
from tools.torchgate_delivery import API, REPO, select


class DeliveryTests(unittest.TestCase):
    revision = "a" * 40

    def select_site(self, private=True, enabled=False, current=True, protected=True,
                    live_private=None, missing=None):
        event = {"repository": {"private": private, "full_name": REPO},
                 "ref": "refs/heads/main", "after": self.revision}
        live = private if live_private is None else live_private

        def request(host, path, token=None):
            if path == API:
                return json.dumps({"private": live, "visibility": "private" if live else "public",
                                   "full_name": REPO})
            if path == API + "/branches/main":
                return json.dumps({"protected": protected, "commit": {
                    "sha": self.revision if current else "b" * 40}})
            self.assertIsNone(token)
            self.assertFalse(private)
            self.assertTrue(enabled)
            if path == API + "/commits/" + self.revision:
                return json.dumps({"sha": self.revision})
            self.assertEqual(host, "raw.githubusercontent.com")
            name = path.removeprefix(f"/{REPO}/{self.revision}/")
            return b"wrong source" if missing == name else Path(name).read_bytes()

        with patch("tools.torchgate_delivery.read", request):
            return select(event, self.revision, enabled, "test")

    def test_private_build_is_never_selected_for_pages_even_if_flag_is_on(self):
        self.assertEqual(self.select_site(enabled=True), (True, "guide"))
        self.assertEqual(self.select_site(private=False), (False, "guide"))
        self.assertEqual(self.select_site(current=False), (True, ""))
        self.assertEqual(self.select_site(protected=False), (True, ""))

    def test_visibility_change_and_missing_public_source_fail_closed(self):
        with self.assertRaises(ValueError):
            self.select_site(private=True, live_private=False)
        with self.assertRaises(ValueError):
            self.select_site(private=False, enabled=True, missing="tools/build.sh")
        self.assertEqual(self.select_site(private=False, enabled=True), (False, "installer"))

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
