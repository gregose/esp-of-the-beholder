# SPDX-License-Identifier: GPL-3.0-or-later
import struct
import tempfile
import unittest
import zlib
from pathlib import Path

from tools.serial_protocol import (
    CHUNK_OFFSET,
    OP_SCREENSHOT_BEGIN,
    OP_SCREENSHOT_CHUNK,
    OP_SCREENSHOT_END,
    PIXEL_RGB565_LE,
    SCREENSHOT_BEGIN,
    Frame,
    ProtocolError,
    ScreenshotAssembler,
    decode_frame,
    decode_capture,
    encode_frame,
    iter_frames,
    key_payload,
    screenshot_bmp,
    text_payload,
    touch_payload,
)


class FrameTests(unittest.TestCase):
    def test_round_trip_and_stream_resynchronization(self):
        encoded = encode_frame(0x10, 0x1234, b"")
        self.assertEqual(decode_frame(encoded), Frame(0x10, 0x1234, b""))
        self.assertEqual(list(iter_frames(b"boot log\n" + encoded)), [Frame(0x10, 0x1234, b"")])

    def test_bad_crc_and_oversized_payload_are_rejected(self):
        encoded = bytearray(encode_frame(1, 2, b"data"))
        encoded[-1] ^= 0x01
        with self.assertRaisesRegex(ProtocolError, "CRC"):
            decode_frame(bytes(encoded))
        with self.assertRaisesRegex(ProtocolError, "exceeds"):
            encode_frame(1, 2, b"x" * 2049)

    def test_input_payload_bounds(self):
        self.assertEqual(touch_payload(0, 799, 479), struct.pack("<BHH", 0, 799, 479))
        with self.assertRaises(ProtocolError):
            touch_payload(0, 800, 0)
        self.assertEqual(key_payload(0x41), b"\x01\x41\x00")
        self.assertEqual(text_payload("EOB"), b"EOB")
        with self.assertRaises(ProtocolError):
            text_payload("é" * 129)


class ScreenshotTests(unittest.TestCase):
    def test_complete_rgb565_transfer(self):
        pixels = struct.pack("<HH", 0xF800, 0x07E0)
        begin = SCREENSHOT_BEGIN.pack(2, 1, PIXEL_RGB565_LE, len(pixels), zlib.crc32(pixels))
        assembler = ScreenshotAssembler()
        self.assertIsNone(assembler.accept(Frame(OP_SCREENSHOT_BEGIN, 7, begin)))
        chunk = CHUNK_OFFSET.pack(0) + pixels
        self.assertIsNone(assembler.accept(Frame(OP_SCREENSHOT_CHUNK, 7, chunk)))
        self.assertEqual(assembler.accept(Frame(OP_SCREENSHOT_END, 7, b"")), pixels)

    def test_missing_chunk_is_rejected(self):
        pixels = b"\0\0\0\0"
        begin = SCREENSHOT_BEGIN.pack(2, 1, PIXEL_RGB565_LE, len(pixels), zlib.crc32(pixels))
        assembler = ScreenshotAssembler()
        assembler.accept(Frame(OP_SCREENSHOT_BEGIN, 1, begin))
        with self.assertRaisesRegex(ProtocolError, "incomplete"):
            assembler.accept(Frame(OP_SCREENSHOT_END, 1, b""))

    def test_bad_image_crc_is_rejected(self):
        pixels = b"\0\0"
        begin = SCREENSHOT_BEGIN.pack(1, 1, PIXEL_RGB565_LE, len(pixels), 0)
        assembler = ScreenshotAssembler()
        assembler.accept(Frame(OP_SCREENSHOT_BEGIN, 1, begin))
        assembler.accept(Frame(OP_SCREENSHOT_CHUNK, 1, CHUNK_OFFSET.pack(0) + pixels))
        with self.assertRaisesRegex(ProtocolError, "CRC"):
            assembler.accept(Frame(OP_SCREENSHOT_END, 1, b""))

    def test_screenshot_frames_must_match_request_sequence(self):
        pixels = b"\0\0"
        begin = SCREENSHOT_BEGIN.pack(1, 1, PIXEL_RGB565_LE, len(pixels), zlib.crc32(pixels))
        assembler = ScreenshotAssembler()
        assembler.accept(Frame(OP_SCREENSHOT_BEGIN, 1, begin))
        with self.assertRaisesRegex(ProtocolError, "sequence mismatch"):
            assembler.accept(Frame(OP_SCREENSHOT_CHUNK, 2, CHUNK_OFFSET.pack(0) + pixels))

    def test_bmp_dimensions_and_rgb565_color(self):
        bmp = screenshot_bmp(1, 1, struct.pack("<H", 0xF800))
        self.assertEqual(bmp[:2], b"BM")
        self.assertEqual(struct.unpack_from("<ii", bmp, 18), (1, 1))
        self.assertEqual(bmp[54:57], b"\0\0\xff")

    def test_decode_capture_writes_bmp(self):
        pixels = struct.pack("<HH", 0xF800, 0x07E0)
        frames = [
            encode_frame(
                OP_SCREENSHOT_BEGIN,
                3,
                SCREENSHOT_BEGIN.pack(2, 1, PIXEL_RGB565_LE, len(pixels), zlib.crc32(pixels)),
            ),
            encode_frame(OP_SCREENSHOT_CHUNK, 3, CHUNK_OFFSET.pack(0) + pixels),
            encode_frame(OP_SCREENSHOT_END, 3),
        ]
        with tempfile.TemporaryDirectory() as temporary:
            capture = Path(temporary) / "screen.frames"
            output = Path(temporary) / "screen.bmp"
            capture.write_bytes(b"boot log\r\n" + b"".join(frames))
            self.assertEqual(decode_capture(capture, output), (2, 1))
            self.assertEqual(output.read_bytes()[:2], b"BM")


if __name__ == "__main__":
    unittest.main()
