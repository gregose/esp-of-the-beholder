# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the portable device frame codec against the host protocol."""

import ctypes
import shutil
import subprocess
import tempfile
import unittest
import zlib
from pathlib import Path

from tools.serial_protocol import (
    MAX_PAYLOAD, ScreenshotAssembler, decode_frame, encode_frame,
    touch_payload, mouse_payload, OP_ACK, OP_ERROR, OP_TOUCH, OP_MOUSE, OP_KEY, OP_TEXT,
    OP_SCREENSHOT_REQUEST, OP_MEMORY,
    OP_SCREENSHOT_BEGIN, OP_SCREENSHOT_COMPRESSED_REQUEST,
    PIXEL_RGB565_LE, PIXEL_ZLIB_RGB565_LE,
)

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


class TextInput(ctypes.Structure):
    _fields_ = [
        ("bytes", ctypes.c_uint8 * 256), ("length", ctypes.c_size_t),
        ("offset", ctypes.c_size_t), ("current", ctypes.c_uint16),
        ("release_pending", ctypes.c_bool),
    ]


class Screen(ctypes.Structure):
    _fields_ = [
        ("width", ctypes.c_uint16), ("height", ctypes.c_uint16),
        ("pixels", ctypes.POINTER(ctypes.c_uint8)),
    ]


SEND = ctypes.CFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint8), ctypes.c_size_t)
INPUT = ctypes.CFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_uint8,
                         ctypes.POINTER(ctypes.c_uint8), ctypes.c_size_t)
ACQUIRE = ctypes.CFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.POINTER(Screen))
RELEASE = ctypes.CFUNCTYPE(None, ctypes.c_void_p)
DIAGNOSTICS = ctypes.CFUNCTYPE(None, ctypes.c_void_p)
COMPRESS = ctypes.CFUNCTYPE(
    ctypes.c_bool,
    ctypes.c_void_p,
    ctypes.POINTER(ctypes.c_uint8),
    ctypes.c_size_t,
    ctypes.POINTER(ctypes.POINTER(ctypes.c_uint8)),
    ctypes.POINTER(ctypes.c_size_t),
)


class Endpoint(ctypes.Structure):
    _fields_ = [
        ("context", ctypes.c_void_p), ("send", SEND), ("input", INPUT),
        ("acquire_screen", ACQUIRE), ("compress_screen", COMPRESS),
        ("release_screen", RELEASE),
        ("memory_diagnostics", DIAGNOSTICS),
        ("output", ctypes.c_uint8 * (MAX_PAYLOAD + 12)),
        ("payload", ctypes.c_uint8 * MAX_PAYLOAD),
        ("input_width", ctypes.c_uint16), ("input_height", ctypes.c_uint16),
    ]


class DeviceFrameTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        library = Path(cls.temp.name) / "protocol.so"
        subprocess.run(
            [
                shutil.which("cc") or "cc", "-std=c11", "-Wall", "-Wextra", "-Werror",
                "-shared", "-fPIC", str(ROOT / "main/protocol_frame.c"),
                str(ROOT / "main/protocol_endpoint.c"), str(ROOT / "main/text_input.c"),
                str(ROOT / "main/touch_gesture.c"),
                "-o", str(library),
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
        cls.lib.protocol_handle.argtypes = [ctypes.POINTER(Endpoint), ctypes.POINTER(Frame)]
        cls.lib.protocol_handle.restype = ctypes.c_bool
        cls.lib.text_input_start.argtypes = [ctypes.POINTER(TextInput), ctypes.POINTER(ctypes.c_uint8), ctypes.c_size_t]
        cls.lib.text_input_start.restype = ctypes.c_bool
        cls.lib.text_input_next.argtypes = [ctypes.POINTER(TextInput), ctypes.POINTER(ctypes.c_uint16),
                                           ctypes.POINTER(ctypes.c_bool)]
        cls.lib.text_input_next.restype = ctypes.c_bool
        cls.lib.touch_gesture_set_text_entry.argtypes = [ctypes.c_bool]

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

    def test_memory_request_runs_once_before_ack_without_input_or_screen(self):
        actions, replies = [], []
        send = SEND(lambda _c, p, n: actions.append("reply") or
                    replies.append(decode_frame(bytes(p[:n]))) or True)
        diagnose = DIAGNOSTICS(lambda _c: actions.append("diagnostics"))
        endpoint = Endpoint(send=send, memory_diagnostics=diagnose)
        frame = Frame(opcode=OP_MEMORY, sequence=41, length=0)
        self.assertTrue(self.lib.protocol_handle(ctypes.byref(endpoint), ctypes.byref(frame)))
        self.assertEqual(actions, ["diagnostics", "reply"])
        self.assertEqual([(r.opcode, r.sequence, r.payload) for r in replies],
                         [(OP_ACK, 41, b"\0")])

        actions.clear()
        payload = (ctypes.c_uint8 * 1)(1)
        frame.length, frame.payload = 1, payload
        self.assertTrue(self.lib.protocol_handle(ctypes.byref(endpoint), ctypes.byref(frame)))
        self.assertEqual(actions, ["reply"])
        self.assertEqual((replies[-1].opcode, replies[-1].payload), (OP_ERROR, b"\x01"))

        frame.length = 0
        endpoint.memory_diagnostics = DIAGNOSTICS()
        self.assertTrue(self.lib.protocol_handle(ctypes.byref(endpoint), ctypes.byref(frame)))
        self.assertEqual((replies[-1].opcode, replies[-1].payload), (OP_ERROR, b"\x02"))

    def test_endpoint_validates_and_delivers_before_acknowledging(self):
        events, replies = [], []
        send = SEND(lambda _c, p, n: replies.append(decode_frame(bytes(p[:n]))) or True)
        accept = INPUT(lambda _c, op, p, n: events.append((op, bytes(p[:n]))) or True)
        endpoint = Endpoint(send=send, input=accept, input_width=800, input_height=480)

        def dispatch(opcode, payload):
            data = (ctypes.c_uint8 * len(payload)).from_buffer_copy(payload)
            frame = Frame(opcode, 9, len(payload), data)
            return self.lib.protocol_handle(ctypes.byref(endpoint), ctypes.byref(frame))

        self.assertTrue(dispatch(OP_TOUCH, touch_payload(0, 799, 479)))
        self.assertEqual(events, [(OP_TOUCH, touch_payload(0, 799, 479))])
        self.assertEqual((replies[-1].opcode, replies[-1].payload), (OP_ACK, b"\0"))
        for action in (0, 1, 2):
            payload = mouse_payload(action, "right", 799, 479)
            self.assertTrue(dispatch(OP_MOUSE, payload))
            self.assertEqual(events[-1], (OP_MOUSE, payload))
            self.assertEqual((replies[-1].opcode, replies[-1].payload), (OP_ACK, b"\0"))
        for opcode, payload in ((OP_KEY, b"\x02\x00\x00"), (OP_KEY, b"\x01\x65\x01"),
                                (OP_MOUSE, b"\0\1\0\0\0"),
                                (OP_MOUSE, b"\0\1\0\0\0\0\0"),
                                (OP_MOUSE, b"\3\1\0\0\0\0"),
                                (OP_MOUSE, b"\0\2\0\0\0\0"),
                                (OP_MOUSE, b"\0\1\x20\3\0\0"),
                                (OP_MOUSE, b"\0\1\0\0\xe0\1"),
                                (OP_TEXT, b"\xc0\x80"), (OP_TEXT, b"\xed\xa0\x80"),
                                (OP_TEXT, b"A\0"), (OP_TEXT, "😀".encode())):
            self.assertTrue(dispatch(opcode, payload))
            self.assertEqual((replies[-1].opcode, replies[-1].payload), (OP_ERROR, b"\x01"))
        self.assertEqual(len(events), 4)
        self.assertTrue(dispatch(OP_TEXT, "é".encode()))
        self.assertEqual(events[-1], (OP_TEXT, "é".encode()))
        endpoint.input_width, endpoint.input_height = 1280, 720
        self.assertTrue(dispatch(OP_TOUCH, touch_payload(0, 1279, 719)))
        self.assertEqual(events[-1], (OP_TOUCH, touch_payload(0, 1279, 719)))
        for payload in (b"\0\x00\x05\0\0", touch_payload(0, 0, 720)):
            self.assertTrue(dispatch(OP_TOUCH, payload))
            self.assertEqual((replies[-1].opcode, replies[-1].payload), (OP_ERROR, b"\x01"))
        endpoint.input_width = endpoint.input_height = 0
        self.assertTrue(dispatch(OP_TOUCH, touch_payload(0, 0, 0)))
        self.assertEqual((replies[-1].opcode, replies[-1].payload), (OP_ERROR, b"\x01"))
        reject = INPUT(lambda *_: False)
        endpoint.input = reject
        self.assertTrue(dispatch(OP_KEY, b"\x01\x41\x00"))
        self.assertEqual((replies[-1].opcode, replies[-1].payload), (OP_ERROR, b"\x02"))

    def test_text_expands_into_ordered_key_pairs(self):
        state = TextInput()
        data = "Aé\n".encode()
        source = (ctypes.c_uint8 * len(data)).from_buffer_copy(data)
        self.assertTrue(self.lib.text_input_start(ctypes.byref(state), source, len(data)))
        self.assertFalse(self.lib.text_input_start(ctypes.byref(state), source, len(data)))
        events = []
        character, pressed = ctypes.c_uint16(), ctypes.c_bool()
        while self.lib.text_input_next(ctypes.byref(state), ctypes.byref(character), ctypes.byref(pressed)):
            events.append((character.value, pressed.value))
        self.assertEqual(events, [(65, True), (65, False), (233, True), (233, False),
                                  (13, True), (13, False)])
        self.assertTrue(self.lib.text_input_start(ctypes.byref(state), source, len(data)))

    def test_serial_key_and_text_are_accepted_during_text_entry(self):
        events, replies = [], []
        send = SEND(lambda _c, p, n: replies.append(decode_frame(bytes(p[:n]))) or True)
        accept = INPUT(lambda _c, op, p, n: events.append((op, bytes(p[:n]))) or True)
        endpoint = Endpoint(send=send, input=accept)
        self.lib.touch_gesture_set_text_entry(True)
        try:
            for opcode, payload in ((OP_KEY, b"\x01\x61\x00"),
                                    (OP_KEY, b"\x00\x61\x00"),
                                    (OP_TEXT, b"ABC")):
                data = (ctypes.c_uint8 * len(payload)).from_buffer_copy(payload)
                frame = Frame(opcode, 9, len(payload), data)
                self.assertTrue(self.lib.protocol_handle(ctypes.byref(endpoint), ctypes.byref(frame)))
                self.assertEqual((replies[-1].opcode, replies[-1].payload), (OP_ACK, b"\0"))
            self.assertEqual(events, [(OP_KEY, b"\x01\x61\x00"),
                                      (OP_KEY, b"\x00\x61\x00"), (OP_TEXT, b"ABC")])
        finally:
            self.lib.touch_gesture_set_text_entry(False)

    def test_endpoint_screenshot_is_chunked_and_releases_on_transport_failure(self):
        pixels = bytes(range(256)) * 10
        source = (ctypes.c_uint8 * len(pixels)).from_buffer_copy(pixels)
        replies, releases = [], []
        send = SEND(lambda _c, p, n: replies.append(decode_frame(bytes(p[:n]))) or True)

        @ACQUIRE
        def acquire(_context, screen):
            screen.contents.width = 80
            screen.contents.height = 16
            screen.contents.pixels = source
            return True

        release = RELEASE(lambda _c: releases.append(True))
        endpoint = Endpoint(send=send, acquire_screen=acquire, release_screen=release)
        request = Frame(OP_SCREENSHOT_REQUEST, 23, 0, None)
        self.assertTrue(self.lib.protocol_handle(ctypes.byref(endpoint), ctypes.byref(request)))
        self.assertEqual(replies[0].opcode, OP_ACK)
        assembler = ScreenshotAssembler()
        result = None
        for reply in replies[1:]:
            result = assembler.accept(reply)
        self.assertEqual(result, pixels)
        self.assertEqual(len(releases), 1)
        fail = SEND(lambda *_: False)
        endpoint.send = fail
        self.assertFalse(self.lib.protocol_handle(ctypes.byref(endpoint), ctypes.byref(request)))
        self.assertEqual(len(releases), 2)

    def test_compressed_request_round_trips_and_raw_request_stays_compatible(self):
        pixels = b"\0" * 64
        source = (ctypes.c_uint8 * len(pixels)).from_buffer_copy(pixels)
        compressed_bytes = zlib.compress(pixels, 1)
        compressed_source = (ctypes.c_uint8 * len(compressed_bytes)).from_buffer_copy(
            compressed_bytes
        )
        replies, releases = [], []
        send = SEND(lambda _c, p, n: replies.append(decode_frame(bytes(p[:n]))) or True)

        @ACQUIRE
        def acquire(_context, screen):
            screen.contents.width = 16
            screen.contents.height = 2
            screen.contents.pixels = source
            return True

        @COMPRESS
        def compress(_context, _pixels, _length, output, output_length):
            output[0] = ctypes.cast(compressed_source, ctypes.POINTER(ctypes.c_uint8))
            output_length[0] = len(compressed_bytes)
            return True

        release = RELEASE(lambda _c: releases.append(True))
        endpoint = Endpoint(
            send=send,
            acquire_screen=acquire,
            compress_screen=compress,
            release_screen=release,
        )

        def request(opcode, sequence):
            frame = Frame(opcode, sequence, 0, None)
            self.assertTrue(self.lib.protocol_handle(ctypes.byref(endpoint), ctypes.byref(frame)))
            response = replies[:]
            replies.clear()
            return response

        response = request(OP_SCREENSHOT_COMPRESSED_REQUEST, 23)
        begin = response[1]
        self.assertEqual(begin.opcode, OP_SCREENSHOT_BEGIN)
        self.assertEqual(begin.payload[4], PIXEL_ZLIB_RGB565_LE)
        self.assertLess(int.from_bytes(begin.payload[5:9], "little"), len(pixels))
        assembler = ScreenshotAssembler()
        result = None
        for reply in response[1:]:
            result = assembler.accept(reply)
        self.assertEqual(result, pixels)

        response = request(OP_SCREENSHOT_REQUEST, 24)
        self.assertEqual(response[1].payload[4], PIXEL_RGB565_LE)
        assembler = ScreenshotAssembler()
        result = None
        for reply in response[1:]:
            result = assembler.accept(reply)
        self.assertEqual(result, pixels)
        self.assertEqual(len(releases), 2)

        reject_compression = COMPRESS(lambda *_: False)
        endpoint.compress_screen = reject_compression
        response = request(OP_SCREENSHOT_COMPRESSED_REQUEST, 25)
        self.assertEqual(response[1].payload[4], PIXEL_RGB565_LE)
        self.assertEqual(len(releases), 3)


if __name__ == "__main__":
    unittest.main()
