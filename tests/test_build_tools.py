# SPDX-License-Identifier: GPL-3.0-or-later
import tempfile
import unittest
import os
import shutil
import subprocess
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
    def run_profile_selection(self, root, profile=None, board=None, complete=False, installer=False):
        tools = root / "tools"
        tools.mkdir()
        shutil.copyfile(Path(__file__).resolve().parents[1] / "tools/build.sh",
                        tools / "build.sh")
        component = root / "third_party/scummvm/backends/platform/esp32/components/scummvm"
        component.mkdir(parents=True)
        (component / "CMakeLists.txt").touch()
        idf = root / "idf"
        idf.mkdir()
        (idf / "export.sh").write_text(
            'idf.py() {\n'
            '  if [[ "$1" == --version ]]; then echo "ESP-IDF v6.1.1"; return; fi\n'
            '  if [[ " $* " == *" set-target "* ]]; then printf "%s\\n" "$@" > idf-args.txt; fi\n'
            f'  return {0 if complete else 17}\n'
            '}\n',
            encoding="utf-8",
        )
        env = dict(os.environ, IDF_PATH=str(idf), PROJECT_SOURCE_REV="a" * 40,
                   PROJECT_VENDOR_DIRTY_PATHS_JSON="[]")
        env.pop("BUILD_PROFILE", None)
        env.pop("BOARD", None)
        env.pop("WEB_INSTALLER", None)
        if installer:
            env["WEB_INSTALLER"] = "1"
        if profile is not None:
            env["BUILD_PROFILE"] = profile
        if board is not None:
            env["BOARD"] = board
        if complete:
            for helper in ("merge_image", "write_manifest"):
                (tools / f"{helper}.py").write_text(
                    'import sys\n'
                    'from pathlib import Path\n'
                    f'Path("{helper}-args.txt").write_text("\\n".join(sys.argv[1:]))\n',
                    encoding="utf-8",
                )
        return subprocess.run(["bash", str(tools / "build.sh")], env=env,
                              capture_output=True, text=True)

    def test_profile_selection_uses_fresh_config_not_root_sdkconfig(self):
        for profile in (None, "debug", "performance"):
            with self.subTest(profile=profile), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                stale_config = root / "sdkconfig"
                stale_config.write_text("CONFIG_COMPILER_OPTIMIZATION_PERF=y\n")
                result = self.run_profile_selection(root, profile)
                self.assertEqual(result.returncode, 17, result.stderr)
                args = (root / "idf-args.txt").read_text().splitlines()
                self.assertIn(f"SDKCONFIG={root}/build/sdkconfig", args)
                defaults = f"SDKCONFIG_DEFAULTS={root}/sdkconfig.defaults"
                if profile == "performance":
                    defaults += f";{root}/sdkconfig.performance"
                self.assertIn(defaults, args)
                self.assertIn("BOARD=sunton", args)
                self.assertEqual(args[-2:], ["set-target", "esp32s3"])
                self.assertEqual(stale_config.read_text(),
                                 "CONFIG_COMPILER_OPTIMIZATION_PERF=y\n")

    def test_installer_requires_explicit_waveshare_debug_before_cleanup(self):
        board = "waveshare-esp32-p4-wifi6-touch-lcd-5"
        for target, profile in ((None, "debug"), ("sunton", "debug"), (board, "performance")):
            with self.subTest(board=target, profile=profile), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                previous = root / "build/sdkconfig"
                previous.parent.mkdir()
                previous.write_bytes(b"previous")
                result = self.run_profile_selection(root, profile, target, installer=True)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(previous.read_bytes(), b"previous")
                self.assertFalse((root / "idf-args.txt").exists())
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            result = self.run_profile_selection(root, "debug", board, complete=True, installer=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            args = (root / "idf-args.txt").read_text().splitlines()
            self.assertIn(f"SDKCONFIG_DEFAULTS={root}/sdkconfig.defaults.{board};{root}/sdkconfig.web-installer", args)
            self.assertIn("PROJECT_VER=installer1-aaaaaaaaaaaaaaaa", args)

    def test_invalid_profile_preserves_previous_outputs(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            image = root / "dist/esp-of-the-beholder-sunton.bin"
            image.parent.mkdir()
            image.write_bytes(b"previous image")
            result = self.run_profile_selection(root, "perfromance")
            self.assertEqual(result.returncode, 2)
            self.assertIn("BUILD_PROFILE must be debug or performance", result.stderr)
            self.assertEqual(image.read_bytes(), b"previous image")
            self.assertFalse((root / "idf-args.txt").exists())

    def test_default_and_explicit_sunton_use_existing_artifact_names(self):
        for board in (None, "sunton"):
            with self.subTest(board=board), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                result = self.run_profile_selection(root, board=board, complete=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                merge_args = (root / "merge_image-args.txt").read_text().splitlines()
                manifest_args = (root / "write_manifest-args.txt").read_text().splitlines()
                self.assertEqual(manifest_args[manifest_args.index("--board") + 1], "sunton")
                self.assertEqual(merge_args,
                                 ["--build-dir", "build", "--output",
                                  "dist/esp-of-the-beholder-sunton.bin"])
                self.assertEqual(manifest_args[manifest_args.index("--image") + 1],
                                 "dist/esp-of-the-beholder-sunton.bin")
                self.assertEqual(manifest_args[manifest_args.index("--output") + 1],
                                 "dist/esp-of-the-beholder-sunton.json")

    def test_waveshare_p4_selects_its_target_defaults_and_artifacts(self):
        board = "waveshare-esp32-p4-wifi6-touch-lcd-5"
        for profile in (None, "performance"):
            with self.subTest(profile=profile), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                result = self.run_profile_selection(root, profile, board=board, complete=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                args = (root / "idf-args.txt").read_text().splitlines()
                defaults = f"SDKCONFIG_DEFAULTS={root}/sdkconfig.defaults.{board}"
                if profile == "performance":
                    defaults += f";{root}/sdkconfig.performance"
                self.assertIn(defaults, args)
                self.assertIn(f"BOARD={board}", args)
                self.assertEqual(args[-2:], ["set-target", "esp32p4"])
                manifest_args = (root / "write_manifest-args.txt").read_text().splitlines()
                self.assertEqual(manifest_args[manifest_args.index("--board") + 1], board)
                self.assertEqual(manifest_args[manifest_args.index("--image") + 1],
                                 f"dist/esp-of-the-beholder-{board}.bin")

    def test_unsupported_board_preserves_build_and_outputs(self):
        for board in ("waveshare-p4", "suntno", "../sunton"):
            with self.subTest(board=board), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                previous = [root / "build/sdkconfig",
                            root / "dist/esp-of-the-beholder-sunton.bin",
                            root / "dist/esp-of-the-beholder-sunton.json"]
                for path in previous:
                    path.parent.mkdir(exist_ok=True)
                    path.write_bytes(b"previous output")
                result = self.run_profile_selection(root, board=board)
                self.assertEqual(result.returncode, 2)
                self.assertIn("BOARD must be sunton or waveshare-esp32-p4-wifi6-touch-lcd-5",
                              result.stderr)
                for path in previous:
                    self.assertEqual(path.read_bytes(), b"previous output")
                self.assertFalse((root / "idf-args.txt").exists())

    def test_component_selection_rejects_unknown_board_and_wrong_target(self):
        component = Path(__file__).resolve().parents[1] / "main/CMakeLists.txt"
        p4 = "waveshare-esp32-p4-wifi6-touch-lcd-5"
        for board, s3, expected in (
            ("sunton", True, None),
            (p4, False, None),
            ("waveshare-p4", False, "Unsupported BOARD"),
            ("sunton", False, "requires the esp32s3 target"),
            (p4, True, "requires the esp32p4 target"),
        ):
            with self.subTest(board=board, s3=s3), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                driver = root / "component.cmake"
                driver.write_text(
                    f'set(BOARD "{board}")\n'
                    f'set(IDF_TARGET {"esp32s3" if s3 else "esp32p4"})\n'
                    f'set(PROJECT_SOURCE_REV {"a" * 40})\n'
                    'set(COMPONENT_LIB stub)\n'
                    'function(idf_build_get_property output property)\n'
                    '  set(${output} "${${property}}" PARENT_SCOPE)\n'
                    'endfunction()\n'
                    'function(idf_component_register)\n'
                    '  cmake_parse_arguments(C "" "" "SRCS;INCLUDE_DIRS;REQUIRES" ${ARGV})\n'
                    f'  file(WRITE "{root}/sources.txt" "${{C_SRCS}}")\n'
                    'endfunction()\n'
                    'function(target_compile_definitions)\n'
                    f'  file(WRITE "{root}/defines.txt" "${{ARGV}}")\n'
                    'endfunction()\n'
                    'function(target_compile_options)\nendfunction()\n'
                    'function(add_custom_command)\nendfunction()\n'
                    'function(target_sources)\nendfunction()\n'
                    f'include("{component}")\n',
                    encoding="utf-8",
                )
                result = subprocess.run(["cmake", "-P", str(driver)], cwd=root,
                                        capture_output=True, text=True)
                if expected:
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn(expected, result.stderr)
                    self.assertFalse((root / "sources.txt").exists())
                else:
                    self.assertEqual(result.returncode, 0, result.stderr)
                    sources = (root / "sources.txt").read_text().split(";")
                    defines = (root / "defines.txt").read_text()
                    self.assertIn("boot_screen.c", sources)
                    self.assertIn('BOOT_SCUMMVM_VERSION="v2026.4.0"', defines)
                    self.assertIn("BOOT_VENDOR_DIRTY=0", defines)
                    if board == "sunton":
                        self.assertEqual(sources[-4:],
                                         ["board_sunton.c", "board_touch.c",
                                          "board_sd.c", "device_input.c"])
                        self.assertIn('BOARD_NAME="Sunton"', defines)
                    else:
                        self.assertNotIn("board_sunton.c", sources)
                        self.assertIn("board_waveshare_esp32_p4_wifi6_touch_lcd_5.c", sources)
                        self.assertIn('BOARD_NAME="Waveshare ESP32-P4-WIFI6-Touch-LCD-5"',
                                      defines)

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
