# SPDX-License-Identifier: GPL-3.0-or-later
import struct
import tempfile
import unittest
import zlib
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
import io
import json
from pathlib import Path
from unittest.mock import patch

from tools.decode_screenshot import main as decode_screenshot_main
from tools.serial_protocol import (
    CHUNK_OFFSET,
    OP_SCREENSHOT_BEGIN,
    OP_SCREENSHOT_CHUNK,
    PIXEL_ZLIB_RGB565_LE,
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

    def test_complete_zlib_rgb565_transfer(self):
        pixels = b"\0" * 64
        compressed = zlib.compress(pixels, 1)
        begin = SCREENSHOT_BEGIN.pack(
            16, 2, PIXEL_ZLIB_RGB565_LE, len(compressed), zlib.crc32(pixels)
        )
        assembler = ScreenshotAssembler()
        self.assertIsNone(assembler.accept(Frame(OP_SCREENSHOT_BEGIN, 7, begin)))
        self.assertIsNone(
            assembler.accept(
                Frame(OP_SCREENSHOT_CHUNK, 7, CHUNK_OFFSET.pack(0) + compressed)
            )
        )
        self.assertEqual(assembler.accept(Frame(OP_SCREENSHOT_END, 7, b"")), pixels)

    def test_truncated_compressed_transfer_resets_for_the_next_capture(self):
        pixels = b"\0" * 64
        compressed = zlib.compress(pixels, 1)
        truncated = compressed[:-1]
        begin = SCREENSHOT_BEGIN.pack(
            16, 2, PIXEL_ZLIB_RGB565_LE, len(truncated), zlib.crc32(pixels)
        )
        assembler = ScreenshotAssembler()
        assembler.accept(Frame(OP_SCREENSHOT_BEGIN, 7, begin))
        assembler.accept(
            Frame(OP_SCREENSHOT_CHUNK, 7, CHUNK_OFFSET.pack(0) + truncated)
        )
        with self.assertRaisesRegex(ProtocolError, "truncated"):
            assembler.accept(Frame(OP_SCREENSHOT_END, 7, b""))

        assembler.accept(
            Frame(
                OP_SCREENSHOT_BEGIN,
                8,
                SCREENSHOT_BEGIN.pack(
                    16, 2, PIXEL_ZLIB_RGB565_LE, len(compressed), zlib.crc32(pixels)
                ),
            )
        )
        assembler.accept(
            Frame(OP_SCREENSHOT_CHUNK, 8, CHUNK_OFFSET.pack(0) + compressed)
        )
        self.assertEqual(assembler.accept(Frame(OP_SCREENSHOT_END, 8, b"")), pixels)

    def test_compressed_expansion_is_bounded_and_out_of_order_chunks_fail(self):
        expected_size = 800 * 480 * 2
        expanded = zlib.compress(b"\0" * (expected_size + 1024), 1)
        begin = SCREENSHOT_BEGIN.pack(
            800, 480, PIXEL_ZLIB_RGB565_LE, len(expanded), 0
        )
        assembler = ScreenshotAssembler()
        assembler.accept(Frame(OP_SCREENSHOT_BEGIN, 7, begin))
        assembler.accept(Frame(OP_SCREENSHOT_CHUNK, 7, CHUNK_OFFSET.pack(0) + expanded))
        with self.assertRaisesRegex(ProtocolError, "exceeds image size"):
            assembler.accept(Frame(OP_SCREENSHOT_END, 7, b""))

        compressed = zlib.compress(b"\0" * 64, 1)
        assembler.accept(
            Frame(
                OP_SCREENSHOT_BEGIN,
                8,
                SCREENSHOT_BEGIN.pack(
                    16, 2, PIXEL_ZLIB_RGB565_LE, len(compressed), zlib.crc32(b"\0" * 64)
                ),
            )
        )
        with self.assertRaisesRegex(ProtocolError, "contiguous and ordered"):
            assembler.accept(
                Frame(OP_SCREENSHOT_CHUNK, 8, CHUNK_OFFSET.pack(1) + compressed)
            )

    def test_compressed_trailing_data_and_bad_stream_are_rejected(self):
        pixels = b"\0" * 64
        compressed = zlib.compress(pixels, 1)
        assembler = ScreenshotAssembler()
        for sequence, stream, message in (
            (7, compressed + b"trailing", "trailing data"),
            (8, b"not-zlib-data", "invalid compressed"),
        ):
            assembler.accept(
                Frame(
                    OP_SCREENSHOT_BEGIN,
                    sequence,
                    SCREENSHOT_BEGIN.pack(
                        16, 2, PIXEL_ZLIB_RGB565_LE, len(stream), zlib.crc32(pixels)
                    ),
                )
            )
            assembler.accept(
                Frame(OP_SCREENSHOT_CHUNK, sequence, CHUNK_OFFSET.pack(0) + stream)
            )
            with self.assertRaisesRegex(ProtocolError, message):
                assembler.accept(Frame(OP_SCREENSHOT_END, sequence, b""))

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

    def test_decoder_records_crc_validated_artifact_latency(self):
        pixels = b"\0\0"
        frames = [
            encode_frame(
                OP_SCREENSHOT_BEGIN,
                3,
                SCREENSHOT_BEGIN.pack(1, 1, PIXEL_RGB565_LE, len(pixels), zlib.crc32(pixels)),
            ),
            encode_frame(OP_SCREENSHOT_CHUNK, 3, CHUNK_OFFSET.pack(0) + pixels),
            encode_frame(OP_SCREENSHOT_END, 3),
        ]
        with tempfile.TemporaryDirectory() as temporary:
            capture = Path(temporary) / "screen.frames"
            output = Path(temporary) / "screen.bmp"
            capture.write_bytes(b"".join(frames))
            started_at = datetime.now(timezone.utc) - timedelta(seconds=1)
            capture.with_suffix(".frames.json").write_text(
                json.dumps(
                    {
                        "request_started_at_utc": started_at.isoformat(),
                        "request_to_capture_seconds": 0.1,
                        "expected_image_crc32": f"{zlib.crc32(pixels):08x}",
                    }
                ),
                encoding="utf-8",
            )
            with patch("sys.argv", ["decode_screenshot", str(capture), str(output)]):
                with redirect_stdout(io.StringIO()):
                    decode_screenshot_main()

            metadata = json.loads(output.with_suffix(".bmp.json").read_text(encoding="utf-8"))
            self.assertTrue(metadata["image_crc32_verified"])
            self.assertEqual(metadata["validated_image_crc32"], f"{zlib.crc32(pixels):08x}")
            self.assertGreaterEqual(
                metadata["request_to_validated_artifact_seconds"], 1.0
            )
            self.assertGreater(metadata["decoder_seconds"], 0)


if __name__ == "__main__":
    unittest.main()
