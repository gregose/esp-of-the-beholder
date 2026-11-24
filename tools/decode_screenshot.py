#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
import argparse
import hashlib
import json
import time
from datetime import datetime, timezone
from pathlib import Path

from .serial_protocol import ProtocolError, decode_capture


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate a raw serial screenshot capture and write a BMP or PNG (chosen by the output suffix)")
    parser.add_argument("capture", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    decode_started = time.monotonic()
    try:
        width, height = decode_capture(args.capture, args.output)
    except ProtocolError as error:
        parser.error(str(error))
    validated_at = datetime.now(timezone.utc)
    capture_metadata_path = args.capture.with_suffix(args.capture.suffix + ".json")
    metadata = {}
    if capture_metadata_path.exists():
        metadata = json.loads(capture_metadata_path.read_text(encoding="utf-8"))
    request_started = metadata.get("request_started_at_utc")
    request_to_validated = None
    if request_started:
        request_to_validated = (
            validated_at - datetime.fromisoformat(request_started)
        ).total_seconds()
    metadata.update(
        {
            "validated_at_utc": validated_at.isoformat(),
            "validated_image_crc32": metadata.get("expected_image_crc32"),
            "image_crc32_verified": True,
            "decoded_width": width,
            "decoded_height": height,
            "decoded_artifact": args.output.name,
            "decoded_artifact_sha256": hashlib.sha256(args.output.read_bytes()).hexdigest(),
            "decoder_seconds": time.monotonic() - decode_started,
            "request_to_validated_artifact_seconds": request_to_validated,
        }
    )
    args.output.with_suffix(args.output.suffix + ".json").write_text(
        json.dumps(metadata, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(f"Wrote CRC-validated {width}x{height} {args.output.suffix[1:].upper()}: {args.output}")


if __name__ == "__main__":
    main()
