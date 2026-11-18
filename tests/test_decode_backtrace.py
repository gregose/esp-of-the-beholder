# SPDX-License-Identifier: GPL-3.0-or-later
import unittest
import subprocess
import sys
import tempfile
from pathlib import Path

from tools.decode_backtrace import addresses


class DecodeBacktraceTests(unittest.TestCase):
    def test_extracts_only_program_counters_from_multiple_traces(self):
        capture = (
            b"ALLOC_FAIL size=1 Backtrace: 0x40371234:0x3fca1234 0x42001000:0x3fca1240\n"
            b"noise 0x42002000:0x3fca1250\n"
            b"Backtrace: 0x40379999:0x3fca1260\r\n"
        )
        self.assertEqual(addresses(capture), ["0x40371234", "0x42001000", "0x40379999"])

    def test_no_trace(self):
        self.assertEqual(addresses(b"ordinary boot log"), [])

    def test_missing_elf_fails_even_without_backtrace(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            capture = root / "boot.raw"
            capture.write_bytes(b"ordinary boot log")
            result = subprocess.run(
                [sys.executable, "-m", "tools.decode_backtrace", str(capture),
                 str(root / "missing.elf"), "--output", str(root / "decoded.txt")],
                capture_output=True, text=True,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("ELF not found", result.stderr)
            self.assertFalse((root / "decoded.txt").exists())


if __name__ == "__main__":
    unittest.main()
