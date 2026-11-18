# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the portable device frame codec against the host protocol."""

import ctypes
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from tools.serial_protocol import MAX_PAYLOAD, decode_frame, encode_frame

ROOT = Path(__file__).resolve().parents[1]


class Receiver(ctypes.Structure):
    _fields_ = [
        ("bytes", ctypes.c_uint8 * (MAX_PAYLOAD + 12)),
        ("used", ctypes.c_size_t),
        ("expected", ctypes.c_size_t),
    ]


class Frame(ctypes.Structure):
    _fields_ = [
        ("opcode", ctypes.c_uint8),
        ("sequence", ctypes.c_uint16),
        ("length", ctypes.c_uint16),
        ("payload", ctypes.POINTER(ctypes.c_uint8)),
    ]


class DeviceFrameTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        library = Path(cls.temp.name) / "protocol.so"
        subprocess.run(
            [
                shutil.which("cc") or "cc", "-std=c11", "-Wall", "-Wextra", "-Werror",
                "-shared", "-fPIC", str(ROOT / "main/protocol_frame.c"), "-o", str(library),
            ],
            check=True,
        )
        cls.lib = ctypes.CDLL(str(library))
        cls.lib.protocol_receive_byte.argtypes = [
            ctypes.POINTER(Receiver), ctypes.c_uint8, ctypes.POINTER(Frame)
        ]
        cls.lib.protocol_receive_byte.restype = ctypes.c_int
        cls.lib.protocol_encode.argtypes = [
            ctypes.POINTER(ctypes.c_uint8), ctypes.c_size_t, ctypes.c_uint8,
            ctypes.c_uint16, ctypes.POINTER(ctypes.c_uint8), ctypes.c_size_t,
        ]
        cls.lib.protocol_encode.restype = ctypes.c_size_t

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def receive(self, receiver, data):
        frame = Frame()
        results = []
        for byte in data:
            result = self.lib.protocol_receive_byte(ctypes.byref(receiver), byte, ctypes.byref(frame))
            if result:
                results.append((result, frame.opcode, frame.sequence,
                                bytes(frame.payload[:frame.length]) if result == 1 else b""))
        return results

    def test_receives_host_frames_and_resynchronizes_after_noise(self):
        receiver = Receiver()
        wire = encode_frame(0x20, 0xabcd, b"\x00\x01\x00\x02\x00")
        self.assertEqual(self.receive(receiver, b"boot E" + wire[:5]), [])
        self.assertEqual(self.receive(receiver, wire[5:]), [(1, 0x20, 0xabcd, wire[8:-4])])
        self.assertEqual(self.receive(receiver, encode_frame(0x10, 4)), [(1, 0x10, 4, b"")])

    def test_rejects_bad_crc_and_oversized_header_then_recovers(self):
        receiver = Receiver()
        bad = bytearray(encode_frame(0x10, 1))
        bad[-1] ^= 1
        self.assertEqual(self.receive(receiver, bad)[0][0], 3)
        self.assertEqual(self.receive(receiver, b"EB\x01\x10\x00\x00\x01\x08")[0][0], 2)
        self.assertEqual(self.receive(receiver, b"EB\x02\x10\x00\x00\x00\x00")[0][0], 2)
        self.assertEqual(self.receive(receiver, encode_frame(0x10, 2)), [(1, 0x10, 2, b"")])

    def test_encodes_maximum_payload_for_host_decoder(self):
        payload = bytes(range(256)) * 8
        source = (ctypes.c_uint8 * len(payload)).from_buffer_copy(payload)
        output = (ctypes.c_uint8 * (len(payload) + 12))()
        size = self.lib.protocol_encode(output, len(output), 0x91, 65535, source, len(payload))
        self.assertEqual(bytes(output[:size]), encode_frame(0x91, 65535, payload))
        self.assertEqual(decode_frame(bytes(output[:size])).payload, payload)
        self.assertEqual(self.receive(Receiver(), bytes(output[:size])), [(1, 0x91, 65535, payload)])
        self.assertEqual(self.lib.protocol_encode(output, len(output) - 1, 0x91, 1, source, len(payload)), 0)


if __name__ == "__main__":
    unittest.main()
