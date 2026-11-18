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
from datetime import datetime, timezone
from pathlib import Path

from .serial_protocol import (
    HEADER,
    MAGIC,
    MAX_PAYLOAD,
    VERSION,
    OP_ACK,
    OP_ERROR,
    OP_KEY,
    OP_SCREENSHOT_END,
    OP_SCREENSHOT_REQUEST,
    OP_TEXT,
    OP_TOUCH,
    Frame,
    ProtocolError,
    decode_frame,
    encode_frame,
    key_payload,
    text_payload,
    touch_payload,
    TOUCH_DOWN,
    TOUCH_MOVE,
    TOUCH_UP,
)


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_IMAGE = ROOT / "dist" / "esp-of-the-beholder-sunton.bin"
DEFAULT_MANIFEST = ROOT / "dist" / "esp-of-the-beholder-sunton.json"


def load_manifest(image: Path, manifest_path: Path) -> dict:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    image_info = manifest["image"]
    digest = hashlib.sha256(image.read_bytes()).hexdigest()
    if image_info["sha256"] != digest or image_info["size_bytes"] != image.stat().st_size:
        raise ValueError("firmware image does not match its build manifest")
    if manifest.get("target") != "esp32s3" or manifest.get("game_data_included") is not False:
        raise ValueError("manifest is not an allowed Sunton firmware build")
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


def capture_screenshot(port, capture, sequence: int) -> None:
    pending = bytearray()
    acknowledged = False
    deadline = time.monotonic() + 10.0
    while time.monotonic() < deadline:
        data = port.read(4096)
        if not data:
            continue
        capture.write(data)
        pending.extend(data)
        deadline = time.monotonic() + 10.0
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
            if not acknowledged:
                if frame.opcode != OP_ACK or not frame.payload or frame.payload[0] != 0:
                    raise ProtocolError("screenshot request was not acknowledged")
                acknowledged = True
            elif frame.opcode == OP_SCREENSHOT_END:
                return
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
    image = args.image.resolve()
    load_manifest(image, args.manifest.resolve())
    command = [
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
    serial = import_serial()
    output = args.output.resolve() if args.command == "screenshot" else None
    manifest = None
    if output:
        manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
        if manifest.get("target") != "esp32s3":
            raise ValueError("manifest is not a Sunton ESP32-S3 build")
        output.parent.mkdir(parents=True, exist_ok=True)

    with ExitStack() as stack:
        port = stack.enter_context(serial.Serial(args.port, args.baud, timeout=0.25))
        if args.command != "screenshot" and args.log_output:
            log_output = args.log_output.resolve()
            log_output.parent.mkdir(parents=True, exist_ok=True)
            port = RecordingPort(port, stack.enter_context(log_output.open("wb")))
        if args.command == "screenshot":
            sequence = next_sequence()
            started = time.monotonic()
            port.write(encode_frame(OP_SCREENSHOT_REQUEST, sequence))
            port.flush()
            with output.open("wb") as capture:
                capture_screenshot(port, capture, sequence)
            output.with_suffix(output.suffix + ".json").write_text(
                json.dumps(
                    {
                        "captured_at_utc": datetime.now(timezone.utc).isoformat(),
                        "port": args.port,
                        "baud": args.baud,
                        "build": manifest,
                        "format": "raw-screenshot-protocol-frames",
                        "size_bytes": output.stat().st_size,
                        "sha256": sha256_file(output),
                        "duration_seconds": time.monotonic() - started,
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
            send_acknowledged(port, OP_TOUCH, touch_payload(TOUCH_DOWN, args.x, args.y))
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
        if args.log_output:
            deadline = time.monotonic() + 1.0
            while time.monotonic() < deadline:
                port.read(4096)
    print(f"{args.command} command acknowledged by device.")


def add_serial_options(parser) -> None:
    parser.add_argument("--port", required=True, help="host serial device, e.g. /dev/cu.usbmodem...")
    parser.add_argument(
        "--baud",
        type=int,
        default=os.environ.get("ESPTOOL_BAUD", "115200"),
        help="serial baud rate (default: ESPTOOL_BAUD or 115200)",
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    flash = commands.add_parser("flash", help="write the merged image without requesting full erase")
    add_serial_options(flash)
    flash.add_argument("--image", type=Path, default=DEFAULT_IMAGE)
    flash.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    flash.add_argument(
        "--confirm-layout-write",
        action="store_true",
        help="confirm writing bootloader, partition table, app, and intervening flash bytes",
    )
    flash.set_defaults(handler=command_flash)

    monitor = commands.add_parser("monitor", help="capture raw UART bytes for later SBX processing")
    add_serial_options(monitor)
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
    add_serial_options(screenshot)
    screenshot.add_argument("--output", type=Path, required=True)
    screenshot.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    screenshot.set_defaults(handler=command_protocol)

    tap = commands.add_parser("tap", help="inject a tap in Sunton screen coordinates")
    add_serial_options(tap)
    tap.add_argument("x", type=int)
    tap.add_argument("y", type=int)
    tap.add_argument("--log-output", type=Path, help="save raw replies and device logs")
    tap.set_defaults(handler=command_protocol)

    drag = commands.add_parser("drag", help="inject a drag in Sunton screen coordinates")
    add_serial_options(drag)
    drag.add_argument("x1", type=int)
    drag.add_argument("y1", type=int)
    drag.add_argument("x2", type=int)
    drag.add_argument("y2", type=int)
    drag.add_argument("--log-output", type=Path, help="save raw replies and device logs")
    drag.set_defaults(handler=command_protocol)

    key = commands.add_parser("key", help="inject a numeric keycode")
    add_serial_options(key)
    key.add_argument("keycode", type=lambda value: int(value, 0))
    key.add_argument("--log-output", type=Path, help="save raw replies and device logs")
    key.set_defaults(handler=command_protocol)

    text = commands.add_parser("text", help="inject up to 256 UTF-8 bytes")
    add_serial_options(text)
    text.add_argument("text")
    text.add_argument("--log-output", type=Path, help="save raw replies and device logs")
    text.set_defaults(handler=command_protocol)

    args = parser.parse_args()
    try:
        args.handler(args)
    except (OSError, RuntimeError, TimeoutError, ValueError, ProtocolError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
