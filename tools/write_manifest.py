#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
import argparse
import hashlib
import json
import os
import re
import shlex
import stat
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCK_PATH = ROOT / "config" / "toolchain.lock.json"
EXCLUDED_ROOT_DIRS = {
    ".git",
    "__pycache__",
    ".pytest_cache",
    ".venv",
    "build",
    "dist",
    "captures",
    "local",
    "managed_components",
}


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


def tree_sha256(
    root: Path, excluded_root_dirs: set[str] | frozenset[str] = frozenset()
) -> str:
    digest = hashlib.sha256()
    root = root.resolve()
    for path in sorted(root.rglob("*"), key=lambda item: item.relative_to(root).as_posix()):
        relative = path.relative_to(root)
        if relative.parts[0] in excluded_root_dirs:
            continue
        if len(relative.parts) == 1 and path.name in {"sdkconfig", "sdkconfig.old"}:
            continue
        if path.suffix in {".pyc", ".pyo"}:
            continue
        metadata = path.lstat()
        if stat.S_ISLNK(metadata.st_mode):
            kind = b"L"
            payload = os.readlink(path).encode("utf-8")
        elif stat.S_ISREG(metadata.st_mode):
            kind = b"F"
            payload = None
        else:
            continue
        relative_bytes = relative.as_posix().encode("utf-8")
        digest.update(len(relative_bytes).to_bytes(4, "big"))
        digest.update(relative_bytes)
        digest.update(kind)
        digest.update(stat.S_IMODE(metadata.st_mode).to_bytes(2, "big"))
        if payload is not None:
            digest.update(len(payload).to_bytes(8, "big"))
            digest.update(payload)
        else:
            with path.open("rb") as source:
                for block in iter(lambda: source.read(1024 * 1024), b""):
                    digest.update(block)
            digest.update(b"\0")
    return digest.hexdigest()


def source_tree_sha256() -> str:
    return tree_sha256(ROOT, EXCLUDED_ROOT_DIRS)


def scummvm_source_tree_sha256() -> str:
    return tree_sha256(ROOT / "third_party" / "scummvm", {".git"})


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--board", required=True)
    parser.add_argument("--build-dir", type=Path, required=True)
    parser.add_argument("--image", type=Path, required=True)
    parser.add_argument("--source-revision", required=True)
    parser.add_argument("--vendor-dirty-paths-json", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    if not re.fullmatch(r"[0-9a-f]{40,64}", args.source_revision):
        parser.error("--source-revision must be a 40- or 64-character lowercase hash")
    try:
        vendor_dirty_paths = json.loads(args.vendor_dirty_paths_json)
    except json.JSONDecodeError as error:
        parser.error(f"--vendor-dirty-paths-json must be a JSON string array: {error}")
    if (
        not isinstance(vendor_dirty_paths, list)
        or any(
            not isinstance(path, str)
            or Path(path).is_absolute()
            or ".." in Path(path).parts
            or not path.startswith("third_party/scummvm/")
            for path in vendor_dirty_paths
        )
    ):
        parser.error("--vendor-dirty-paths-json must contain repository-relative ScummVM paths")

    lock = json.loads(LOCK_PATH.read_text(encoding="utf-8"))
    board = lock["boards"].get(args.board)
    if board is None:
        parser.error(f"--board {args.board!r} is not in {LOCK_PATH.name}")
    project = json.loads((args.build_dir / "project_description.json").read_text(encoding="utf-8"))
    if project["target"] != board["target"]:
        parser.error(f"build target {project['target']} does not match {args.board} ({board['target']})")
    compiler = subprocess.run(
        [project["c_compiler"], "--version"],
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
        "board": args.board,
        "target": board["target"],
        "flash": {
            "configured_size": board["flash_size"],
            "verified_on_device": board["flash_size_verified_on_device"],
        },
        "esp_idf": lock["esp_idf"],
        "compiler": compiler,
        "scummvm": {
            **lock["scummvm"],
            "source_tree_sha256": scummvm_source_tree_sha256(),
            "dirty": bool(vendor_dirty_paths),
            "dirty_paths": vendor_dirty_paths,
        },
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
