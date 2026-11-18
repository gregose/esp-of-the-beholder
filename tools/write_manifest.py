#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
import argparse
import hashlib
import json
import re
import shlex
import subprocess
from datetime import datetime, timezone
from pathlib import Path

if __package__:
    from .scummvm_patches import patch_manifest
else:
    from scummvm_patches import patch_manifest


ROOT = Path(__file__).resolve().parents[1]
LOCK_PATH = ROOT / "config" / "toolchain.lock.json"
EXCLUDED_DIRS = {".git", "__pycache__", ".pytest_cache", ".venv", "build", "dist", "captures", "local"}


def flash_offsets(flash_args: Path) -> list[dict[str, str]]:
    tokens = shlex.split(flash_args.read_text(encoding="utf-8"))
    offsets = []
    for index, token in enumerate(tokens[:-1]):
        if re.fullmatch(r"0x[0-9a-fA-F]+", token):
            offsets.append(
                {
                    "offset": token.lower(),
                    "image": Path(tokens[index + 1]).name,
                }
            )
    if not offsets:
        raise ValueError(f"No flash offsets found in {flash_args}")
    return offsets


def source_tree_sha256() -> str:
    digest = hashlib.sha256()
    for path in sorted(ROOT.rglob("*")):
        if not path.is_file() or any(part in EXCLUDED_DIRS for part in path.relative_to(ROOT).parts):
            continue
        if path.name == "sdkconfig" or path.name == "sdkconfig.old" or path.suffix in {".pyc", ".pyo"}:
            continue
        relative = path.relative_to(ROOT).as_posix().encode("utf-8")
        digest.update(len(relative).to_bytes(4, "big"))
        digest.update(relative)
        with path.open("rb") as source:
            for block in iter(lambda: source.read(1024 * 1024), b""):
                digest.update(block)
    return digest.hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--build-dir", type=Path, required=True)
    parser.add_argument("--image", type=Path, required=True)
    parser.add_argument("--source-revision", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    if not re.fullmatch(r"[0-9a-f]{40,64}", args.source_revision):
        parser.error("--source-revision must be a 40- or 64-character lowercase hash")

    lock = json.loads(LOCK_PATH.read_text(encoding="utf-8"))
    compiler = subprocess.run(
        ["xtensa-esp-elf-gcc", "--version"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.splitlines()[0]
    image = args.image.resolve()
    image_hash = hashlib.sha256()
    with image.open("rb") as image_file:
        for block in iter(lambda: image_file.read(1024 * 1024), b""):
            image_hash.update(block)
    manifest = {
        "format_version": 1,
        "built_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_revision": args.source_revision,
        "source_tree_sha256": source_tree_sha256(),
        "target": lock["target"],
        "flash": {
            "configured_size": lock["flash_size"],
            "verified_on_device": lock["flash_size_verified_on_device"],
        },
        "esp_idf": lock["esp_idf"],
        "compiler": compiler,
        "scummvm": lock["scummvm"],
        "scummvm_patches": patch_manifest(),
        "image": {
            "file": image.name,
            "size_bytes": image.stat().st_size,
            "sha256": image_hash.hexdigest(),
            "flash_offsets": flash_offsets(args.build_dir / "flash_args"),
        },
        "game_data_included": False,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
