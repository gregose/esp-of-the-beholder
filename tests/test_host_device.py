# SPDX-License-Identifier: GPL-3.0-or-later
import hashlib
import io
import json
import sys
import tempfile
import unittest
import zlib
from argparse import Namespace
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from tools.host_device import capture_screenshot, command_flash, command_monitor, command_protocol, main, read_frame
from tools.serial_protocol import (
    CHUNK_OFFSET,
    OP_ACK,
    OP_ERROR,
    OP_MOUSE,
    OP_MEMORY,
    OP_SCREENSHOT_BEGIN,
    OP_SCREENSHOT_CHUNK,
    OP_SCREENSHOT_COMPRESSED_REQUEST,
    OP_SCREENSHOT_END,
    OP_SCREENSHOT_REQUEST,
    OP_TOUCH,
    ProtocolError,
    SCREENSHOT_BEGIN,
    encode_frame,
    decode_frame,
    mouse_payload,
    touch_payload,
)


def screenshot_frames(sequence, pixel_format=1):
    pixels = b"\0\0"
    begin = SCREENSHOT_BEGIN.pack(
        1, 1, pixel_format, len(pixels), zlib.crc32(pixels)
    )
    return b"".join(
        (
            encode_frame(OP_ACK, sequence, b"\0"),
            encode_frame(OP_SCREENSHOT_BEGIN, sequence, begin),
            encode_frame(OP_SCREENSHOT_CHUNK, sequence, CHUNK_OFFSET.pack(0) + pixels),
            encode_frame(OP_SCREENSHOT_END, sequence),
        )
    )


class FakeSerialPort:
    def __init__(self, chunks=()):
        self.chunks = list(chunks)
        self.rts_states = []
        self.dtr_states = []
        self.timeout = 0.25

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, _size):
        return self.chunks.pop(0) if self.chunks else b""

    def setRTS(self, state):
        self.rts_states.append(state)

    def setDTR(self, state):
        self.dtr_states.append(state)


def flash_args(directory, target="esp32s3", digest=None, board=None):
    image = directory / "firmware.bin"
    image.write_bytes(b"image bytes")
    manifest_path = directory / "manifest.json"
    manifest = {
        "target": target,
        "game_data_included": False,
        **({"board": board} if board else {}),
        "image": {
            "sha256": digest or hashlib.sha256(image.read_bytes()).hexdigest(),
            "size_bytes": image.stat().st_size,
        },
    }
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    return Namespace(
        confirm_layout_write=True,
        image=image,
        manifest=manifest_path,
        port="/dev/ttyTEST",
        baud=460800,
        board=board or "sunton",
    )


class HostFlashTests(unittest.TestCase):
    def test_memory_cli_requires_log_and_uses_runtime_baud(self):
        argv = ["host_device", "memory", "--port", "/dev/ttyTEST",
                "--log-output", "captures/memory.raw"]
        with patch("sys.argv", argv), patch.dict("os.environ", {"ESP_SERIAL_BAUD": "230400"}), \
                patch("tools.host_device.command_protocol") as handler:
            main()
        args = handler.call_args.args[0]
        self.assertEqual((args.command, args.baud, args.log_output),
                         ("memory", 230400, Path("captures/memory.raw")))
        with patch("sys.argv", argv[:4]), self.assertRaises(SystemExit), \
                patch("sys.stderr", new_callable=io.StringIO):
            main()

    def test_memory_command_captures_diagnostics_before_ack_and_reports_rejection(self):
        class MemoryPort(FakeSerialPort):
            def __init__(self, reply_opcode):
                super().__init__()
                self.clock = 0.0
                self.pending = bytearray()
                self.requests = []
                self.reply_opcode = reply_opcode

            def write(self, data):
                request = decode_frame(data)
                self.requests.append(request)
                self.pending.extend(b"I memory: requested internal free=123 largest=100 min=90\n")
                payload = b"\0" if self.reply_opcode == OP_ACK else b"\x03"
                self.pending.extend(encode_frame(self.reply_opcode, request.sequence, payload))
                return len(data)

            def flush(self):
                pass

            def read(self, size):
                self.clock += 0.01 if self.pending else 0.25
                data = bytes(self.pending[:size])
                del self.pending[:size]
                return data

        with tempfile.TemporaryDirectory() as temporary:
            for opcode in (OP_ACK, OP_ERROR):
                with self.subTest(opcode=opcode):
                    port = MemoryPort(opcode)
                    serial_module = SimpleNamespace(Serial=Mock(return_value=port))
                    log = Path(temporary) / "memory.raw"
                    args = Namespace(command="memory", port="/dev/ttyTEST",
                                     baud=230400, log_output=log)
                    with patch("tools.host_device.import_serial", return_value=serial_module), \
                            patch("tools.host_device.time.monotonic", side_effect=lambda: port.clock), \
                            redirect_stdout(io.StringIO()) as output:
                        if opcode == OP_ERROR:
                            with self.assertRaisesRegex(ProtocolError, "device rejected command"):
                                command_protocol(args)
                            self.assertNotIn("acknowledged", output.getvalue())
                        else:
                            command_protocol(args)
                            self.assertIn("memory command acknowledged", output.getvalue())
                    self.assertEqual([(r.opcode, r.payload) for r in port.requests], [(OP_MEMORY, b"")])
                    self.assertIn(b"memory: requested internal free=123", log.read_bytes())
                    self.assertEqual(port.rts_states, [])
                    self.assertEqual(port.dtr_states, [])

    def test_press_cli_uses_runtime_baud(self):
        argv = ["host_device", "press", "--port", "/dev/ttyTEST", "--hold-ms", "200", "12", "34"]
        with patch("sys.argv", argv), patch.dict("os.environ", {"ESP_SERIAL_BAUD": "230400"}), \
                patch("tools.host_device.command_protocol") as handler:
            main()
        args = handler.call_args.args[0]
        self.assertEqual((args.command, args.baud, args.hold_ms, args.x, args.y),
                         ("press", 230400, 200, 12, 34))

    def test_tap_selects_right_mouse_or_legacy_left_touch(self):
        for button, opcode, payloads in (
            ("left", OP_TOUCH, [touch_payload(a, 600, 120) for a in (0, 2)]),
            ("right", OP_MOUSE, [mouse_payload(a, "right", 600, 120) for a in (0, 2)]),
        ):
            with self.subTest(button=button):
                port = FakeSerialPort()
                serial_module = SimpleNamespace(Serial=Mock(return_value=port))
                args = Namespace(command="tap", port="/dev/ttyTEST", baud=115200,
                                 button=button, x=600, y=120, log_output=None)
                with patch("tools.host_device.import_serial", return_value=serial_module), patch(
                    "tools.host_device.send_acknowledged"
                ) as send, redirect_stdout(io.StringIO()):
                    command_protocol(args)
                self.assertEqual([c.args for c in send.call_args_list],
                                 [(port, opcode, p) for p in payloads])

    def test_press_holds_touch_down_before_release(self):
        port = FakeSerialPort()
        serial_module = SimpleNamespace(Serial=Mock(return_value=port))
        args = Namespace(command="press", port="/dev/ttyTEST", baud=115200,
                         x=40, y=330, hold_ms=800, log_output=None)
        clock = iter([100.0, 100.0, 100.5, 100.9])
        with patch("tools.host_device.import_serial", return_value=serial_module), patch(
            "tools.host_device.send_acknowledged"
        ) as send, patch("tools.host_device.time.monotonic", side_effect=lambda: next(clock)), \
                redirect_stdout(io.StringIO()):
            command_protocol(args)
        self.assertEqual([c.args for c in send.call_args_list],
                         [(port, OP_TOUCH, touch_payload(a, 40, 330)) for a in (0, 2)])

    def test_press_limits_log_read_to_remaining_hold(self):
        clock = [0.0]

        class TimeoutPort(FakeSerialPort):
            def __init__(self):
                super().__init__()
                self.timeout = 0.25
                self.read_timeouts = []

            def read(self, _size):
                self.read_timeouts.append(self.timeout)
                clock[0] += self.timeout
                return b""

        port = TimeoutPort()
        serial_module = SimpleNamespace(Serial=Mock(return_value=port))
        sent_at = []
        with tempfile.TemporaryDirectory() as temporary:
            args = Namespace(command="press", port="/dev/ttyTEST", baud=115200,
                             x=40, y=330, hold_ms=400,
                             log_output=Path(temporary) / "press.raw")
            with patch("tools.host_device.import_serial", return_value=serial_module), patch(
                "tools.host_device.send_acknowledged", side_effect=lambda *args: sent_at.append(clock[0])
            ), patch("tools.host_device.time.monotonic", side_effect=lambda: clock[0]), \
                    redirect_stdout(io.StringIO()):
                command_protocol(args)

        self.assertAlmostEqual(sent_at[1] - sent_at[0], 0.4)
        self.assertAlmostEqual(port.read_timeouts[0], 0.25)
        self.assertAlmostEqual(port.read_timeouts[1], 0.15)
        self.assertEqual(port.timeout, 0.25)

    def test_press_rejects_out_of_range_hold(self):
        port = FakeSerialPort()
        serial_module = SimpleNamespace(Serial=Mock(return_value=port))
        args = Namespace(command="press", port="/dev/ttyTEST", baud=115200,
                         x=40, y=330, hold_ms=10001, log_output=None)
        with patch("tools.host_device.import_serial", return_value=serial_module), patch(
            "tools.host_device.send_acknowledged"
        ) as send, self.assertRaisesRegex(ValueError, "hold-ms"):
            command_protocol(args)
        serial_module.Serial.assert_not_called()
        send.assert_not_called()

    def test_mouse_payload_rejects_bad_button_action_and_coordinates(self):
        for action, button, x, y in (
            (3, "right", 0, 0), (0, "middle", 0, 0), (0, "right", 1280, 0),
            (0, "right", 0, 1280), (0, "right", -1, 0),
        ):
            with self.assertRaises(ProtocolError):
                mouse_payload(action, button, x, y)

    def test_hash_mismatch_is_rejected_before_esptool(self):
        with tempfile.TemporaryDirectory() as temporary:
            args = flash_args(Path(temporary), digest="0" * 64)
            with patch("tools.host_device.subprocess.run") as run:
                with self.assertRaisesRegex(ValueError, "does not match"):
                    command_flash(args)
            run.assert_not_called()

    def test_wrong_target_is_rejected_before_esptool(self):
        with tempfile.TemporaryDirectory() as temporary:
            args = flash_args(Path(temporary), target="esp32p4")
            with patch("tools.host_device.subprocess.run") as run:
                with self.assertRaisesRegex(ValueError, "sunton"):
                    command_flash(args)
            run.assert_not_called()

    def test_board_manifest_mismatch_is_rejected_before_esptool(self):
        p4 = "waveshare-esp32-p4-wifi6-touch-lcd-5"
        for target, manifest_board, selected in (
            ("esp32p4", p4, "sunton"),
            ("esp32s3", None, p4),
            ("esp32s3", p4, p4),
        ):
            with self.subTest(selected=selected, target=target), \
                    tempfile.TemporaryDirectory() as temporary:
                args = flash_args(Path(temporary), target=target, board=manifest_board)
                args.board = selected
                with patch("tools.host_device.subprocess.run") as run:
                    with self.assertRaisesRegex(ValueError, selected):
                        command_flash(args)
                run.assert_not_called()

    def test_p4_image_uses_manifest_chip(self):
        p4 = "waveshare-esp32-p4-wifi6-touch-lcd-5"
        with tempfile.TemporaryDirectory() as temporary:
            args = flash_args(Path(temporary), target="esp32p4", board=p4)
            with patch("tools.host_device.subprocess.run") as run:
                with redirect_stdout(io.StringIO()):
                    command_flash(args)
            command = run.call_args.args[0]
            self.assertEqual(command[command.index("--chip") + 1], "esp32p4")
            self.assertEqual(command[-2:], ["0x0", str(args.image.resolve())])

    def test_valid_image_uses_only_the_merged_image_at_zero(self):
        with tempfile.TemporaryDirectory() as temporary:
            args = flash_args(Path(temporary))
            with patch("tools.host_device.subprocess.run") as run:
                with redirect_stdout(io.StringIO()):
                    command_flash(args)
            command = run.call_args.args[0]
            self.assertEqual(
                command,
                [
                    sys.executable,
                    "-m",
                    "esptool",
                    "--chip",
                    "esp32s3",
                    "--port",
                    args.port,
                    "--baud",
                    str(args.baud),
                    "write_flash",
                    "0x0",
                    str(args.image.resolve()),
                ],
            )
            self.assertEqual(run.call_args.kwargs, {"check": True})


class HostMonitorTests(unittest.TestCase):
    def test_bounded_capture_writes_count_hash_and_unknown_build_identity(self):
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "capture.raw"
            port = FakeSerialPort([b"boot log"])
            serial_module = SimpleNamespace(Serial=Mock(return_value=port))
            args = Namespace(
                port="/dev/ttyTEST",
                baud=115200,
                output=output,
                seconds=2.0,
                manifest=None,
                reset=False,
            )
            with patch("tools.host_device.import_serial", return_value=serial_module), patch(
                "tools.host_device.time.monotonic", side_effect=[0.0, 0.5, 2.1]
            ):
                with redirect_stdout(io.StringIO()):
                    command_monitor(args)

            data = output.read_bytes()
            sidecar = json.loads(output.with_suffix(".raw.json").read_text(encoding="utf-8"))
            self.assertEqual(data, b"boot log")
            self.assertEqual(sidecar["bytes_captured"], len(data))
            self.assertEqual(sidecar["sha256"], hashlib.sha256(data).hexdigest())
            self.assertIsNone(sidecar["build_manifest"])
            self.assertFalse(sidecar["reset_on_open"])
            serial_module.Serial.assert_called_once_with(args.port, args.baud, timeout=0.25)

    def test_reset_option_toggles_rts_before_capture(self):
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "capture.raw"
            port = FakeSerialPort([b"boot log"])
            serial_module = SimpleNamespace(Serial=Mock(return_value=port))
            args = Namespace(
                port="/dev/ttyTEST",
                baud=115200,
                output=output,
                seconds=1.0,
                manifest=None,
                reset=True,
            )
            with patch("tools.host_device.import_serial", return_value=serial_module), patch(
                "tools.host_device.time.monotonic", side_effect=[0.0, 0.5, 1.1]
            ), patch("tools.host_device.time.sleep") as sleep:
                with redirect_stdout(io.StringIO()):
                    command_monitor(args)

            self.assertEqual(port.rts_states, [False, True, False])
            self.assertEqual(port.dtr_states, [False])
            self.assertEqual(
                [call_args for call_args, _ in sleep.call_args_list],
                [(0.1,), (0.1,)],
            )
            sidecar = json.loads(output.with_suffix(".raw.json").read_text(encoding="utf-8"))
            self.assertTrue(sidecar["reset_on_open"])
            self.assertEqual(output.read_bytes(), b"boot log")

    def test_open_port_error_is_not_swallowed(self):
        with tempfile.TemporaryDirectory() as temporary:
            args = Namespace(
                port="/dev/ttyTEST",
                baud=115200,
                output=Path(temporary) / "capture.raw",
                seconds=1.0,
                manifest=None,
                reset=False,
            )
            serial_module = SimpleNamespace(Serial=Mock(side_effect=OSError("port busy")))
            with patch("tools.host_device.import_serial", return_value=serial_module):
                with self.assertRaisesRegex(OSError, "port busy"):
                    command_monitor(args)

    def test_negative_capture_duration_is_rejected_before_opening_port(self):
        args = Namespace(
            seconds=-1.0,
            port="/dev/ttyTEST",
            baud=115200,
            output=Path("/tmp/unused-capture.raw"),
            manifest=None,
        )
        with patch("tools.host_device.import_serial") as import_serial:
            with self.assertRaisesRegex(ValueError, "nonnegative"):
                command_monitor(args)
        import_serial.assert_not_called()

    def test_frame_timeout_is_reported(self):
        with patch("tools.host_device.time.monotonic", side_effect=[0.0, 2.0]):
            with self.assertRaisesRegex(TimeoutError, "timed out"):
                read_frame(FakeSerialPort(), timeout=1.0)

    def test_screenshot_records_elapsed_time(self):
        class CapturePort(FakeSerialPort):
            def __init__(self):
                self.data = screenshot_frames(7)
                self.writes = []

            def read(self, size):
                result, self.data = self.data[:size], self.data[size:]
                return result

            def write(self, data):
                self.writes.append(data)
                return len(data)

            def flush(self):
                pass

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            manifest = root / "manifest.json"
            manifest.write_text(json.dumps({"target": "esp32s3"}), encoding="utf-8")
            output = root / "capture.frames"
            args = Namespace(command="screenshot", port="/dev/ttyTEST", baud=115200,
                             output=output, manifest=manifest, raw=False)
            fake_port = CapturePort()
            serial_module = SimpleNamespace(Serial=Mock(return_value=fake_port))
            with patch("tools.host_device.import_serial", return_value=serial_module), patch(
                "tools.host_device.next_sequence", return_value=7
            ), redirect_stdout(io.StringIO()):
                command_protocol(args)
            sidecar = json.loads(output.with_suffix(".frames.json").read_text(encoding="utf-8"))
            self.assertGreaterEqual(sidecar["duration_seconds"], 0)
            self.assertGreaterEqual(sidecar["request_to_capture_seconds"], 0)
            self.assertEqual(sidecar["wire_pixel_format"], 1)
            self.assertEqual(
                decode_frame(fake_port.writes[0]).opcode,
                OP_SCREENSHOT_COMPRESSED_REQUEST,
            )
            self.assertEqual(sidecar["sha256"], hashlib.sha256(output.read_bytes()).hexdigest())

    def test_screenshot_bulk_capture_preserves_noise_and_split_frames(self):
        raw = b"boot noise\n" + screenshot_frames(7)
        capture = io.BytesIO()
        capture_screenshot(FakeSerialPort([raw[:1], raw[1:19], raw[19:31], raw[31:]]), capture, 7)
        self.assertEqual(capture.getvalue(), raw)

    def test_screenshot_noise_does_not_extend_idle_timeout(self):
        with patch("tools.host_device.time.monotonic", side_effect=[0.0, 0.5, 10.1]):
            with self.assertRaisesRegex(TimeoutError, "timed out"):
                capture_screenshot(
                    FakeSerialPort([b"continuous boot-log noise"]), io.BytesIO(), 7
                )

    def test_screenshot_falls_back_to_raw_for_older_firmware(self):
        class CapturePort(FakeSerialPort):
            def __init__(self):
                super().__init__(
                    [encode_frame(OP_ERROR, 7, b"\x03"), screenshot_frames(8)]
                )
                self.writes = []

            def write(self, data):
                self.writes.append(data)
                return len(data)

            def flush(self):
                pass

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            manifest = root / "manifest.json"
            manifest.write_text(json.dumps({"target": "esp32s3"}), encoding="utf-8")
            output = root / "capture.frames"
            args = Namespace(command="screenshot", port="/dev/ttyTEST", baud=921600,
                             output=output, manifest=manifest, raw=False)
            fake_port = CapturePort()
            serial_module = SimpleNamespace(Serial=Mock(return_value=fake_port))
            with patch("tools.host_device.import_serial", return_value=serial_module), patch(
                "tools.host_device.next_sequence", side_effect=[7, 8]
            ), redirect_stdout(io.StringIO()):
                command_protocol(args)
            requests = [decode_frame(data).opcode for data in fake_port.writes]
            self.assertEqual(requests, [0x11, OP_SCREENSHOT_REQUEST])
            metadata = json.loads(output.with_suffix(".frames.json").read_text(encoding="utf-8"))
            self.assertIn("retried raw", metadata["firmware_compatibility_fallback"])
            self.assertEqual(metadata["wire_pixel_format"], 1)

    def test_screenshot_raw_option_uses_legacy_request(self):
        class CapturePort(FakeSerialPort):
            def __init__(self):
                self.data = screenshot_frames(7)
                self.writes = []

            def read(self, size):
                result, self.data = self.data[:size], self.data[size:]
                return result

            def write(self, data):
                self.writes.append(data)
                return len(data)

            def flush(self):
                pass

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            manifest = root / "manifest.json"
            manifest.write_text(json.dumps({"target": "esp32s3"}), encoding="utf-8")
            output = root / "capture.frames"
            args = Namespace(command="screenshot", port="/dev/ttyTEST", baud=115200,
                             output=output, manifest=manifest, raw=True)
            fake_port = CapturePort()
            serial_module = SimpleNamespace(Serial=Mock(return_value=fake_port))
            with patch("tools.host_device.import_serial", return_value=serial_module), patch(
                "tools.host_device.next_sequence", return_value=7
            ), redirect_stdout(io.StringIO()):
                command_protocol(args)
            self.assertEqual(decode_frame(fake_port.writes[0]).opcode, OP_SCREENSHOT_REQUEST)
            metadata = json.loads(output.with_suffix(".frames.json").read_text(encoding="utf-8"))
            self.assertEqual(metadata["requested_codec"], "raw")

    def test_screenshot_rejects_unsuccessful_ack(self):
        raw = encode_frame(OP_ACK, 7, b"\1")
        with self.assertRaisesRegex(ValueError, "not acknowledged"):
            capture_screenshot(FakeSerialPort([raw]), io.BytesIO(), 7)

    def test_input_can_capture_raw_device_logs(self):
        class CapturePort(FakeSerialPort):
            def __init__(self):
                self.data = (encode_frame(OP_ACK, 7, b"\0") +
                             b"input source=injected key down\n" +
                             encode_frame(OP_ACK, 7, b"\0") +
                             b"input source=injected key up\n")

            def read(self, size):
                result, self.data = self.data[:size], self.data[size:]
                if not result:
                    import time
                    time.sleep(0.01)
                return result

            def write(self, data):
                return len(data)

            def flush(self):
                pass

        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "input.raw"
            args = Namespace(command="key", port="/dev/ttyTEST", baud=115200,
                             keycode=65, log_output=output)
            serial_module = SimpleNamespace(Serial=Mock(return_value=CapturePort()))
            with patch("tools.host_device.import_serial", return_value=serial_module), patch(
                "tools.host_device.next_sequence", return_value=7
            ), redirect_stdout(io.StringIO()):
                command_protocol(args)
            self.assertIn(b"input source=injected key down", output.read_bytes())
            self.assertIn(b"input source=injected key up", output.read_bytes())


if __name__ == "__main__":
    unittest.main()
