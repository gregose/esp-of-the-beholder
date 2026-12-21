# SPDX-License-Identifier: GPL-3.0-or-later
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.installer_delivery import API, REPO, select
from tools.package_installer import check_site


class DeliveryTests(unittest.TestCase):
    revision = "a" * 40

    def select_site(self, private=True, enabled=False, current=True, protected=True,
                    live_private=None, missing=None, ref="refs/heads/main"):
        event = {"repository": {"private": private, "full_name": REPO},
                 "ref": ref, "after": self.revision}
        live = private if live_private is None else live_private

        def request(host, path, token=None):
            if path == API:
                return json.dumps({"private": live, "visibility": "private" if live else "public",
                                   "full_name": REPO})
            self.assertEqual(ref, "refs/heads/main")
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

        with patch("tools.installer_delivery.read", request):
            return select(event, self.revision, enabled, "test")

    def test_private_build_is_never_selected_for_pages_even_if_flag_is_on(self):
        self.assertEqual(self.select_site(enabled=True), (True, "guide"))
        self.assertEqual(self.select_site(private=False), (False, "guide"))
        self.assertEqual(self.select_site(current=False), (True, ""))
        self.assertEqual(self.select_site(protected=False), (True, ""))

    def test_ci_push_only_retains_private_artifacts_and_never_selects_pages(self):
        ref = "refs/heads/ci/86-firmware"
        self.assertEqual(self.select_site(ref=ref, enabled=True), (True, ""))
        self.assertEqual(self.select_site(ref=ref, private=False, enabled=True), (False, ""))
        with self.assertRaisesRegex(ValueError, "visibility"):
            self.select_site(ref=ref, live_private=False)

    def test_other_refs_cannot_opt_into_private_artifacts(self):
        for ref in ("refs/pull/86/merge", "refs/tags/ci/test", "refs/heads/feature",
                    "refs/heads/ci/", "refs/heads/ci/nested/test"):
            with self.subTest(ref=ref), self.assertRaises(ValueError):
                self.select_site(ref=ref)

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
