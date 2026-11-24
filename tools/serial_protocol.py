#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""M1 serial framing and offline screenshot decoding for the Sunton target."""

import struct
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator, Optional


MAGIC = b"EB"
VERSION = 1
MAX_PAYLOAD = 2048
MAX_WIDTH = 800
MAX_HEIGHT = 480
HEADER = struct.Struct("<2sBBHH")
CRC = struct.Struct("<I")
SCREENSHOT_BEGIN = struct.Struct("<HHBII")
CHUNK_OFFSET = struct.Struct("<I")

OP_ACK = 0x80
OP_ERROR = 0x81
OP_SCREENSHOT_REQUEST = 0x10
OP_SCREENSHOT_COMPRESSED_REQUEST = 0x11
OP_TOUCH = 0x20
OP_KEY = 0x21
OP_TEXT = 0x22
OP_SCREENSHOT_BEGIN = 0x90
OP_SCREENSHOT_CHUNK = 0x91
OP_SCREENSHOT_END = 0x92

TOUCH_DOWN = 0
TOUCH_MOVE = 1
TOUCH_UP = 2
PIXEL_RGB565_LE = 1
PIXEL_ZLIB_RGB565_LE = 2


class ProtocolError(ValueError):
    pass


@dataclass(frozen=True)
class Frame:
    opcode: int
    sequence: int
    payload: bytes


def encode_frame(opcode: int, sequence: int, payload: bytes = b"") -> bytes:
    if not 0 <= opcode <= 0xFF:
        raise ProtocolError("opcode must fit in one byte")
    if not 0 <= sequence <= 0xFFFF:
        raise ProtocolError("sequence must fit in two bytes")
    if len(payload) > MAX_PAYLOAD:
        raise ProtocolError(f"payload exceeds {MAX_PAYLOAD} bytes")
    header = HEADER.pack(MAGIC, VERSION, opcode, sequence, len(payload))
    checksum = zlib.crc32(header[2:] + payload) & 0xFFFFFFFF
    return header + payload + CRC.pack(checksum)


def decode_frame(data: bytes) -> Frame:
    if len(data) < HEADER.size + CRC.size:
        raise ProtocolError("truncated frame")
    magic, version, opcode, sequence, payload_length = HEADER.unpack_from(data)
    if magic != MAGIC:
        raise ProtocolError("invalid frame magic")
    if version != VERSION:
        raise ProtocolError(f"unsupported protocol version {version}")
    if payload_length > MAX_PAYLOAD:
        raise ProtocolError(f"payload exceeds {MAX_PAYLOAD} bytes")
    expected_length = HEADER.size + payload_length + CRC.size
    if len(data) != expected_length:
        raise ProtocolError("frame length does not match header")
    payload = data[HEADER.size : HEADER.size + payload_length]
    received_crc = CRC.unpack_from(data, HEADER.size + payload_length)[0]
    expected_crc = zlib.crc32(data[2 : HEADER.size] + payload) & 0xFFFFFFFF
    if received_crc != expected_crc:
        raise ProtocolError("frame CRC mismatch")
    return Frame(opcode, sequence, payload)


def iter_frames(data: bytes) -> Iterator[Frame]:
    """Yield valid frames from a raw serial capture, skipping logs and corrupt bytes."""
    cursor = 0
    while True:
        start = data.find(MAGIC, cursor)
        if start < 0:
            return
        if len(data) - start < HEADER.size:
            return
        try:
            _, version, _, _, payload_length = HEADER.unpack_from(data, start)
            if version != VERSION or payload_length > MAX_PAYLOAD:
                raise ProtocolError("invalid frame header")
            end = start + HEADER.size + payload_length + CRC.size
            if end > len(data):
                return
            yield decode_frame(data[start:end])
            cursor = end
        except ProtocolError:
            cursor = start + 1


def touch_payload(action: int, x: int, y: int) -> bytes:
    if action not in (TOUCH_DOWN, TOUCH_MOVE, TOUCH_UP):
        raise ProtocolError("invalid touch action")
    if not 0 <= x < MAX_WIDTH or not 0 <= y < MAX_HEIGHT:
        raise ProtocolError("touch coordinates are outside the 800x480 Sunton surface")
    return struct.pack("<BHH", action, x, y)


def key_payload(keycode: int, pressed: bool = True) -> bytes:
    if not 0 <= keycode <= 0xFFFF:
        raise ProtocolError("keycode must fit in two bytes")
    return struct.pack("<BH", int(pressed), keycode)


def text_payload(text: str) -> bytes:
    payload = text.encode("utf-8")
    if (not payload or len(payload) > 256 or
            any(ord(c) > 0xFFFF or ord(c) == 0x7F or
                (ord(c) < 0x20 and ord(c) not in (8, 9, 10, 13, 27)) for c in text)):
        raise ProtocolError("text must contain 1-256 UTF-8 bytes of supported BMP characters")
    return payload


class ScreenshotAssembler:
    def __init__(self) -> None:
        self._reset()

    def _reset(self) -> None:
        self.width = 0
        self.height = 0
        self.pixel_format = 0
        self.total = 0
        self._expected_crc = 0
        self._pixels = bytearray()
        self._active = False
        self._sequence = None

    def accept(self, frame: Frame) -> Optional[bytes]:
        try:
            return self._accept(frame)
        except ProtocolError:
            self._reset()
            raise

    def _accept(self, frame: Frame) -> Optional[bytes]:
        if frame.opcode == OP_SCREENSHOT_BEGIN:
            if self._active:
                raise ProtocolError("screenshot already in progress")
            if len(frame.payload) != SCREENSHOT_BEGIN.size:
                raise ProtocolError("invalid screenshot header")
            self.width, self.height, self.pixel_format, self.total, self._expected_crc = (
                SCREENSHOT_BEGIN.unpack(frame.payload)
            )
            image_size = self.width * self.height * 2
            if (
                not 0 < self.width <= MAX_WIDTH
                or not 0 < self.height <= MAX_HEIGHT
                or self.pixel_format not in (PIXEL_RGB565_LE, PIXEL_ZLIB_RGB565_LE)
                or (
                    self.pixel_format == PIXEL_RGB565_LE
                    and self.total != image_size
                )
                or (
                    self.pixel_format == PIXEL_ZLIB_RGB565_LE
                    and not 0 < self.total < image_size
                )
            ):
                raise ProtocolError("unsupported screenshot dimensions or format")
            self._pixels = bytearray()
            self._active = True
            self._sequence = frame.sequence
            return None

        if frame.opcode == OP_SCREENSHOT_CHUNK:
            if not self._active or len(frame.payload) <= CHUNK_OFFSET.size:
                raise ProtocolError("invalid screenshot chunk")
            if frame.sequence != self._sequence:
                raise ProtocolError("screenshot chunk sequence mismatch")
            offset = CHUNK_OFFSET.unpack_from(frame.payload)[0]
            chunk = frame.payload[CHUNK_OFFSET.size :]
            if offset != len(self._pixels):
                raise ProtocolError("screenshot chunks must be contiguous and ordered")
            if len(self._pixels) + len(chunk) > self.total:
                raise ProtocolError("screenshot chunk exceeds declared image size")
            self._pixels.extend(chunk)
            return None

        if frame.opcode == OP_SCREENSHOT_END:
            if not self._active or frame.payload:
                raise ProtocolError("invalid screenshot end")
            if frame.sequence != self._sequence:
                raise ProtocolError("screenshot end sequence mismatch")
            if len(self._pixels) != self.total:
                raise ProtocolError("screenshot is incomplete")
            if self.pixel_format == PIXEL_ZLIB_RGB565_LE:
                try:
                    decoder = zlib.decompressobj()
                    pixels = decoder.decompress(
                        self._pixels, self.width * self.height * 2 + 1
                    )
                except zlib.error as error:
                    raise ProtocolError("invalid compressed screenshot") from error
                expected_size = self.width * self.height * 2
                if len(pixels) > expected_size or decoder.unconsumed_tail:
                    raise ProtocolError("compressed screenshot exceeds image size")
                if not decoder.eof:
                    raise ProtocolError("compressed screenshot stream is truncated")
                if decoder.unused_data:
                    raise ProtocolError("compressed screenshot has trailing data")
                if len(pixels) != expected_size:
                    raise ProtocolError("decompressed screenshot size is incorrect")
            else:
                pixels = bytes(self._pixels)
            if zlib.crc32(pixels) & 0xFFFFFFFF != self._expected_crc:
                raise ProtocolError("screenshot CRC mismatch")
            self._active = False
            self._sequence = None
            return pixels
        return None


def screenshot_bmp(width: int, height: int, rgb565: bytes) -> bytes:
    if not 0 < width <= MAX_WIDTH or not 0 < height <= MAX_HEIGHT:
        raise ProtocolError("invalid bitmap dimensions")
    if len(rgb565) != width * height * 2:
        raise ProtocolError("RGB565 data size does not match dimensions")

    row_size = (width * 3 + 3) & ~3
    pixel_data = bytearray()
    for y in range(height - 1, -1, -1):
        row = rgb565[y * width * 2 : (y + 1) * width * 2]
        for (pixel,) in struct.iter_unpack("<H", row):
            red = (pixel >> 11) & 0x1F
            green = (pixel >> 5) & 0x3F
            blue = pixel & 0x1F
            pixel_data.extend(
                (
                    (blue * 255 + 15) // 31,
                    (green * 255 + 31) // 63,
                    (red * 255 + 15) // 31,
                )
            )
        pixel_data.extend(b"\0" * (row_size - width * 3))

    file_size = 14 + 40 + len(pixel_data)
    file_header = struct.pack("<2sIHHI", b"BM", file_size, 0, 0, 54)
    info_header = struct.pack(
        "<IiiHHIIiiII", 40, width, height, 1, 24, 0, len(pixel_data), 2835, 2835, 0, 0
    )
    return file_header + info_header + pixel_data


def decode_capture(capture_path: Path, output_path: Path) -> tuple[int, int]:
    assembler = ScreenshotAssembler()
    for frame in iter_frames(capture_path.read_bytes()):
        pixels = assembler.accept(frame)
        if pixels is not None:
            output_path.write_bytes(screenshot_bmp(assembler.width, assembler.height, pixels))
            return assembler.width, assembler.height
    raise ProtocolError("no complete screenshot found in capture")
