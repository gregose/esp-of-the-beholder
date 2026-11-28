# SPDX-License-Identifier: GPL-3.0-or-later
import unittest
import subprocess
import sys
import tempfile
from pathlib import Path

from tools.decode_backtrace import addr2line, addresses


class DecodeBacktraceTests(unittest.TestCase):
    def test_extracts_only_program_counters_from_multiple_traces(self):
        capture = (
            b"ALLOC_FAIL size=1 Backtrace: 0x40371234:0x3fca1234 0x42001000:0x3fca1240\n"
            b"noise 0x42002000:0x3fca1250\n"
            b"Backtrace: 0x40379999:0x3fca1260\r\n"
        )
        self.assertEqual(addresses(capture), ["0x40371234", "0x42001000", "0x40379999"])

    def test_extracts_riscv_panic_registers_in_capture_order(self):
        capture = (
            b"Guru Meditation Error: Core  0 panic'ed (Load access fault)\n"
            b"MEPC    : 0x4000abcd  RA      : 0x4ff01234  SP      : 0x4ff3f000\n"
            b"ALLOC_FAIL size=1 Backtrace: 0x40001000:0x4ff3f100\n"
        )
        self.assertEqual(addresses(capture), ["0x4000abcd", "0x4ff01234", "0x40001000"])

    def test_addr2line_follows_elf_machine(self):
        with tempfile.TemporaryDirectory() as directory:
            elf = Path(directory) / "app.elf"
            for machine, tool in ((94, "xtensa"), (243, "riscv32")):
                elf.write_bytes(b"\x7fELF" + bytes(14) + machine.to_bytes(2, "little"))
                self.assertTrue(addr2line(elf).startswith(tool))
            elf.write_bytes(b"\x7fELF" + bytes(14) + (3).to_bytes(2, "little"))
            with self.assertRaises(ValueError):
                addr2line(elf)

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
