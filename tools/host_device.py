#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Host-only USB flash/serial tools. Do not run these commands inside SBX."""

import argparse
import hashlib
import json
import os
import secrets
import subprocess
import sys
import time
from contextlib import ExitStack
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from .serial_protocol import (
    HEADER,
    MAGIC,
    MAX_HEIGHT,
    MAX_PAYLOAD,
    MAX_WIDTH,
    VERSION,
    OP_ACK,
    OP_ERROR,
    OP_KEY,
    OP_MEMORY,
    OP_MOUSE,
    OP_SCREENSHOT_BEGIN,
    OP_SCREENSHOT_CHUNK,
    OP_SCREENSHOT_COMPRESSED_REQUEST,
    OP_SCREENSHOT_END,
    OP_SCREENSHOT_REQUEST,
    OP_TEXT,
    OP_TOUCH,
    Frame,
    ProtocolError,
    PIXEL_RGB565_LE,
    PIXEL_ZLIB_RGB565_LE,
    SCREENSHOT_BEGIN,
    decode_frame,
    encode_frame,
    key_payload,
    mouse_payload,
    text_payload,
    touch_payload,
    TOUCH_DOWN,
    TOUCH_MOVE,
    TOUCH_UP,
)


ROOT = Path(__file__).resolve().parents[1]
BOARDS = {"sunton": "esp32s3", "waveshare-esp32-p4-wifi6-touch-lcd-5": "esp32p4"}


def board_artifact(board: str, suffix: str) -> Path:
    return ROOT / "dist" / f"esp-of-the-beholder-{board}{suffix}"


def check_manifest_board(manifest: dict, board: str) -> None:
    # Manifests predating board selection are Sunton builds without a board field.
    manifest_board = manifest.get("board", "sunton")
    if manifest_board != board or BOARDS.get(board) != manifest.get("target"):
        raise ValueError(f"manifest is not an allowed {board} firmware build")
MAX_PRESS_HOLD_MS = 10000


def load_manifest(image: Path, manifest_path: Path, board: str = "sunton") -> dict:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    image_info = manifest["image"]
    digest = hashlib.sha256(image.read_bytes()).hexdigest()
    if image_info["sha256"] != digest or image_info["size_bytes"] != image.stat().st_size:
        raise ValueError("firmware image does not match its build manifest")
    check_manifest_board(manifest, board)
    if manifest.get("game_data_included") is not False:
        raise ValueError(f"manifest is not an allowed {board} firmware build")
    return manifest


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def import_serial():
    try:
        import serial
    except ImportError as error:
        raise RuntimeError("Install host dependencies with: python3 -m pip install -r requirements-host.txt") from error
    return serial


def read_exact(port, count: int, deadline: float) -> bytes:
    data = bytearray()
    while len(data) < count and time.monotonic() < deadline:
        chunk = port.read(count - len(data))
        if chunk:
            data.extend(chunk)
    if len(data) != count:
        raise TimeoutError("timed out waiting for a complete serial frame")
    return bytes(data)


def read_frame(port, timeout: float = 10.0) -> tuple[bytes, Frame]:
    deadline = time.monotonic() + timeout
    previous = b""
    while time.monotonic() < deadline:
        byte = port.read(1)
        if not byte:
            continue
        if previous == MAGIC[:1] and byte == MAGIC[1:]:
            header_bytes = previous + byte + read_exact(port, HEADER.size - 2, deadline)
            _, _, _, _, payload_length = HEADER.unpack(header_bytes)
            if payload_length > MAX_PAYLOAD:
                previous = byte
                continue
            rest = read_exact(port, payload_length + 4, deadline)
            raw = header_bytes + rest
            try:
                return raw, decode_frame(raw)
            except ProtocolError:
                previous = b""
                continue
        previous = byte if byte == MAGIC[:1] else b""
    raise TimeoutError("timed out waiting for a serial frame")


class UnsupportedCompressionError(ProtocolError):
    pass


@dataclass(frozen=True)
class ScreenshotTransfer:
    width: int
    height: int
    pixel_format: int
    total_bytes: int
    image_crc32: int


def capture_screenshot(port, capture, sequence: int) -> ScreenshotTransfer:
    pending = bytearray()
    acknowledged = False
    transfer = None
    started = time.monotonic()
    absolute_deadline = started + 90.0
    deadline = min(started + 10.0, absolute_deadline)
    while time.monotonic() < deadline:
        data = port.read(4096)
        if not data:
            continue
        capture.write(data)
        pending.extend(data)
        while True:
            start = pending.find(MAGIC)
            if start < 0:
                pending[:] = pending[-1:] if pending.endswith(MAGIC[:1]) else b""
                break
            if start:
                del pending[:start]
            if len(pending) < HEADER.size:
                break
            _, version, _, _, length = HEADER.unpack_from(pending)
            if version != VERSION or length > MAX_PAYLOAD:
                del pending[0]
                continue
            frame_size = HEADER.size + length + 4
            if len(pending) < frame_size:
                break
            try:
                frame = decode_frame(bytes(pending[:frame_size]))
            except ProtocolError:
                del pending[0]
                continue
            del pending[:frame_size]
            if frame.sequence != sequence:
                continue
            deadline = min(time.monotonic() + 10.0, absolute_deadline)
            if not acknowledged:
                if frame.opcode == OP_ERROR and frame.payload:
                    if frame.payload[0] == 3:
                        raise UnsupportedCompressionError(
                            "device firmware does not support compressed screenshots"
                        )
                    raise ProtocolError(
                        f"screenshot request failed with device error {frame.payload[0]}"
                    )
                if frame.opcode != OP_ACK or not frame.payload or frame.payload[0] != 0:
                    raise ProtocolError("screenshot request was not acknowledged")
                acknowledged = True
            elif frame.opcode == OP_SCREENSHOT_BEGIN:
                if transfer is not None or len(frame.payload) != SCREENSHOT_BEGIN.size:
                    raise ProtocolError("invalid or duplicate screenshot header")
                width, height, pixel_format, total_bytes, image_crc32 = SCREENSHOT_BEGIN.unpack(
                    frame.payload
                )
                image_size = width * height * 2
                if pixel_format not in (PIXEL_RGB565_LE, PIXEL_ZLIB_RGB565_LE):
                    raise ProtocolError(f"unsupported screenshot pixel format {pixel_format}")
                if (
                    not 0 < width <= MAX_WIDTH
                    or not 0 < height <= MAX_HEIGHT
                    or (
                        pixel_format == PIXEL_RGB565_LE
                        and total_bytes != image_size
                    )
                    or (
                        pixel_format == PIXEL_ZLIB_RGB565_LE
                        and not 0 < total_bytes < image_size
                    )
                ):
                    raise ProtocolError("invalid screenshot dimensions or transfer size")
                transfer = ScreenshotTransfer(
                    width, height, pixel_format, total_bytes, image_crc32
                )
            elif frame.opcode == OP_SCREENSHOT_CHUNK:
                if transfer is None:
                    raise ProtocolError("screenshot chunk arrived before its header")
            elif frame.opcode == OP_SCREENSHOT_END:
                if frame.payload or transfer is None:
                    raise ProtocolError("invalid screenshot end")
                return transfer
    raise TimeoutError("timed out waiting for screenshot frames")


def next_sequence() -> int:
    return secrets.randbelow(0x10000)


class RecordingPort:
    def __init__(self, port, capture):
        self.port = port
        self.capture = capture

    def read(self, size):
        data = self.port.read(size)
        self.capture.write(data)
        return data

    def write(self, data):
        return self.port.write(data)

    def flush(self):
        return self.port.flush()


def send_acknowledged(port, opcode: int, payload: bytes = b"") -> int:
    sequence = next_sequence()
    port.write(encode_frame(opcode, sequence, payload))
    port.flush()
    _, reply = read_frame(port)
    if reply.sequence != sequence:
        raise ProtocolError("response sequence does not match command")
    if reply.opcode == OP_ERROR:
        raise ProtocolError(f"device rejected command: {reply.payload.hex()}")
    if reply.opcode != OP_ACK or not reply.payload or reply.payload[0] != 0:
        raise ProtocolError("device returned an invalid or unsuccessful acknowledgement")
    return sequence


def command_flash(args) -> None:
    if not args.confirm_layout_write:
        raise RuntimeError(
            "This merged image writes the bootloader, partition table, app, and intervening bytes. "
            "Pass --confirm-layout-write only after the user approves that write."
        )
    board = getattr(args, "board", "sunton")
    image = (args.image or board_artifact(board, ".bin")).resolve()
    manifest = load_manifest(image, (args.manifest or board_artifact(board, ".json")).resolve(), board)
    command = [
        sys.executable,
        "-m",
        "esptool",
        "--chip",
        manifest["target"],
        "--port",
        args.port,
        "--baud",
        str(args.baud),
        "write_flash",
        "0x0",
        str(image),
    ]
    subprocess.run(command, check=True)
    print(f"Flashed {image}; no full-chip erase requested.")


def command_monitor(args) -> None:
    if args.seconds < 0:
        raise ValueError("--seconds must be nonnegative; use 0 to capture until interrupted")
    serial = import_serial()
    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    metadata = {
        "captured_at_utc": datetime.now(timezone.utc).isoformat(),
        "port": args.port,
        "baud": args.baud,
        "format": "raw-uart",
        "build_manifest": None,
    }
    if args.manifest:
        metadata["build_manifest"] = json.loads(args.manifest.read_text(encoding="utf-8"))
    metadata["reset_on_open"] = args.reset
    start = time.monotonic()
    count = 0
    try:
        with serial.Serial(args.port, args.baud, timeout=0.25) as port, output.open("wb") as capture:
            if args.reset:
                port.setDTR(False)
                port.setRTS(False)
                time.sleep(0.1)
                port.setRTS(True)
                time.sleep(0.1)
                port.setRTS(False)
            while args.seconds <= 0 or time.monotonic() - start < args.seconds:
                data = port.read(4096)
                if data:
                    capture.write(data)
                    capture.flush()
                    count += len(data)
    except KeyboardInterrupt:
        pass
    metadata["bytes_captured"] = count
    metadata["sha256"] = sha256_file(output)
    output.with_suffix(output.suffix + ".json").write_text(
        json.dumps(metadata, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(f"Captured {count} bytes to {output}")


def command_protocol(args) -> None:
    if args.command == "press" and not 0 <= args.hold_ms <= MAX_PRESS_HOLD_MS:
        raise ValueError(f"--hold-ms must be between 0 and {MAX_PRESS_HOLD_MS}")
    serial = import_serial()
    output = args.output.resolve() if args.command == "screenshot" else None
    manifest = None
    if output:
        board = getattr(args, "board", "sunton")
        manifest_path = args.manifest or board_artifact(board, ".json")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        check_manifest_board(manifest, board)
        output.parent.mkdir(parents=True, exist_ok=True)

    with ExitStack() as stack:
        serial_port = stack.enter_context(serial.Serial(args.port, args.baud, timeout=0.25))
        port = serial_port
        if args.command != "screenshot" and args.log_output:
            log_output = args.log_output.resolve()
            log_output.parent.mkdir(parents=True, exist_ok=True)
            port = RecordingPort(port, stack.enter_context(log_output.open("wb")))
        if args.command == "screenshot":
            sequence = next_sequence()
            request_started_at = datetime.now(timezone.utc)
            started = time.monotonic()

            def send_screenshot_request(opcode: int, request_sequence: int) -> None:
                request = encode_frame(opcode, request_sequence)
                if port.write(request) != len(request):
                    raise OSError("failed to write complete screenshot request")
                port.flush()

            with output.open("wb") as capture:
                legacy_fallback = None
                if getattr(args, "raw", False):
                    request_opcode = OP_SCREENSHOT_REQUEST
                    send_screenshot_request(request_opcode, sequence)
                    transfer = capture_screenshot(port, capture, sequence)
                else:
                    request_opcode = OP_SCREENSHOT_COMPRESSED_REQUEST
                    send_screenshot_request(request_opcode, sequence)
                    try:
                        transfer = capture_screenshot(port, capture, sequence)
                    except UnsupportedCompressionError:
                        legacy_fallback = "firmware rejected compressed request; retried raw"
                        sequence = next_sequence()
                        request_opcode = OP_SCREENSHOT_REQUEST
                        send_screenshot_request(request_opcode, sequence)
                        transfer = capture_screenshot(port, capture, sequence)
            request_completed_at = datetime.now(timezone.utc)
            request_to_capture_seconds = time.monotonic() - started
            output.with_suffix(output.suffix + ".json").write_text(
                json.dumps(
                    {
                        "captured_at_utc": request_completed_at.isoformat(),
                        "request_started_at_utc": request_started_at.isoformat(),
                        "request_completed_at_utc": request_completed_at.isoformat(),
                        "port": args.port,
                        "baud": args.baud,
                        "build": manifest,
                        "format": "raw-screenshot-protocol-frames",
                        "requested_codec": "raw" if getattr(args, "raw", False) else "zlib",
                        "wire_pixel_format": transfer.pixel_format,
                        "wire_bytes": transfer.total_bytes,
                        "image_width": transfer.width,
                        "image_height": transfer.height,
                        "expected_image_crc32": f"{transfer.image_crc32:08x}",
                        "firmware_compatibility_fallback": legacy_fallback,
                        "size_bytes": output.stat().st_size,
                        "sha256": sha256_file(output),
                        "duration_seconds": request_to_capture_seconds,
                        "request_to_capture_seconds": request_to_capture_seconds,
                    },
                    indent=2,
                    sort_keys=True,
                )
                + "\n",
                encoding="utf-8",
            )
            print(f"Captured raw screenshot protocol frames to {output}; decode them in SBX.")
            return

        if args.command == "tap":
            if args.button == "right":
                send_acknowledged(port, OP_MOUSE, mouse_payload(TOUCH_DOWN, args.button, args.x, args.y))
                send_acknowledged(port, OP_MOUSE, mouse_payload(TOUCH_UP, args.button, args.x, args.y))
            else:
                send_acknowledged(port, OP_TOUCH, touch_payload(TOUCH_DOWN, args.x, args.y))
                send_acknowledged(port, OP_TOUCH, touch_payload(TOUCH_UP, args.x, args.y))
        elif args.command == "press":
            send_acknowledged(port, OP_TOUCH, touch_payload(TOUCH_DOWN, args.x, args.y))
            release_at = time.monotonic() + args.hold_ms / 1000.0
            while True:
                remaining = release_at - time.monotonic()
                if remaining <= 0:
                    break
                serial_port.timeout = min(0.25, remaining)
                port.read(4096)
            serial_port.timeout = 0.25
            send_acknowledged(port, OP_TOUCH, touch_payload(TOUCH_UP, args.x, args.y))
        elif args.command == "drag":
            send_acknowledged(port, OP_TOUCH, touch_payload(TOUCH_DOWN, args.x1, args.y1))
            send_acknowledged(port, OP_TOUCH, touch_payload(TOUCH_MOVE, args.x2, args.y2))
            send_acknowledged(port, OP_TOUCH, touch_payload(TOUCH_UP, args.x2, args.y2))
        elif args.command == "key":
            send_acknowledged(port, OP_KEY, key_payload(args.keycode, True))
            send_acknowledged(port, OP_KEY, key_payload(args.keycode, False))
        elif args.command == "text":
            send_acknowledged(port, OP_TEXT, text_payload(args.text))
        elif args.command == "memory":
            send_acknowledged(port, OP_MEMORY)
        if args.log_output:
            deadline = time.monotonic() + 1.0
            while time.monotonic() < deadline:
                port.read(4096)
    print(f"{args.command} command acknowledged by device.")


def add_serial_options(parser, default_baud: int) -> None:
    parser.add_argument("--port", required=True, help="host serial device, e.g. /dev/cu.usbmodem...")
    parser.add_argument(
        "--baud",
        type=int,
        default=default_baud,
        help="serial baud rate for this operation",
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    flash = commands.add_parser("flash", help="write the merged image without requesting full erase")
    add_serial_options(flash, int(os.environ.get("ESPTOOL_BAUD", "115200")))
    flash.add_argument("--board", choices=sorted(BOARDS), default="sunton")
    flash.add_argument("--image", type=Path, help="defaults to the selected board's dist image")
    flash.add_argument("--manifest", type=Path, help="defaults to the selected board's dist manifest")
    flash.add_argument(
        "--confirm-layout-write",
        action="store_true",
        help="confirm writing bootloader, partition table, app, and intervening flash bytes",
    )
    flash.set_defaults(handler=command_flash)

    monitor = commands.add_parser("monitor", help="capture raw UART bytes for later SBX processing")
    add_serial_options(monitor, int(os.environ.get("ESP_SERIAL_BAUD", "230400")))
    monitor.add_argument("--output", type=Path, required=True)
    monitor.add_argument("--seconds", type=float, default=0, help="0 captures until interrupted")
    monitor.add_argument(
        "--reset",
        action="store_true",
        help="request an RTS hard reset immediately before capturing",
    )
    monitor.add_argument(
        "--manifest",
        type=Path,
        help="optional manifest for a firmware image independently known to be installed",
    )
    monitor.set_defaults(handler=command_monitor)

    screenshot = commands.add_parser("screenshot", help="request a screenshot and save raw frames")
    add_serial_options(screenshot, int(os.environ.get("ESP_SERIAL_BAUD", "230400")))
    screenshot.add_argument("--output", type=Path, required=True)
    screenshot.add_argument("--board", choices=sorted(BOARDS), default="sunton")
    screenshot.add_argument("--manifest", type=Path,
                            help="defaults to the selected board's dist manifest")
    screenshot.add_argument("--raw", action="store_true", help="request uncompressed RGB565")
    screenshot.set_defaults(handler=command_protocol)

    tap = commands.add_parser("tap", help="inject a tap in the board's logical screen coordinates")
    add_serial_options(tap, int(os.environ.get("ESP_SERIAL_BAUD", "230400")))
    tap.add_argument("x", type=int)
    tap.add_argument("y", type=int)
    tap.add_argument("--button", choices=("left", "right"), default="left",
                     help="right uses MOUSE opcode 0x23; default preserves legacy TOUCH")
    tap.add_argument("--log-output", type=Path, help="save raw replies and device logs")
    tap.set_defaults(handler=command_protocol)

    press = commands.add_parser("press", help="hold a touch for a fixed time, e.g. a long-press or arrow repeat")
    add_serial_options(press, int(os.environ.get("ESP_SERIAL_BAUD", "230400")))
    press.add_argument("x", type=int)
    press.add_argument("y", type=int)
    press.add_argument("--hold-ms", type=int, required=True,
                       help=f"time between touch down and up (0-{MAX_PRESS_HOLD_MS})")
    press.add_argument("--log-output", type=Path, help="save raw replies and device logs")
    press.set_defaults(handler=command_protocol)

    drag = commands.add_parser("drag", help="inject a drag in the board's logical screen coordinates")
    add_serial_options(drag, int(os.environ.get("ESP_SERIAL_BAUD", "230400")))
    drag.add_argument("x1", type=int)
    drag.add_argument("y1", type=int)
    drag.add_argument("x2", type=int)
    drag.add_argument("y2", type=int)
    drag.add_argument("--log-output", type=Path, help="save raw replies and device logs")
    drag.set_defaults(handler=command_protocol)

    key = commands.add_parser("key", help="inject a numeric keycode")
    add_serial_options(key, int(os.environ.get("ESP_SERIAL_BAUD", "230400")))
    key.add_argument("keycode", type=lambda value: int(value, 0))
    key.add_argument("--log-output", type=Path, help="save raw replies and device logs")
    key.set_defaults(handler=command_protocol)

    text = commands.add_parser("text", help="inject up to 256 UTF-8 bytes")
    add_serial_options(text, int(os.environ.get("ESP_SERIAL_BAUD", "230400")))
    text.add_argument("text")
    text.add_argument("--log-output", type=Path, help="save raw replies and device logs")
    text.set_defaults(handler=command_protocol)

    memory = commands.add_parser("memory", help="request one heap diagnostic checkpoint")
    add_serial_options(memory, int(os.environ.get("ESP_SERIAL_BAUD", "230400")))
    memory.add_argument("--log-output", type=Path, required=True,
                        help="save raw replies and memory diagnostic logs")
    memory.set_defaults(handler=command_protocol)

    args = parser.parse_args()
    try:
        args.handler(args)
    except (OSError, RuntimeError, TimeoutError, ValueError, ProtocolError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
