#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
import hashlib
import argparse
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PATCH_DIR = ROOT / "patches" / "scummvm"


def patch_manifest() -> dict:
    files = []
    digest = hashlib.sha256()
    for path in sorted(PATCH_DIR.glob("*.patch")):
        relative = path.relative_to(ROOT).as_posix()
        file_hash = hashlib.sha256(path.read_bytes()).hexdigest()
        files.append({"file": relative, "sha256": file_hash})
        digest.update(relative.encode("utf-8"))
        digest.update(b"\0")
        digest.update(bytes.fromhex(file_hash))
    if not files:
        raise RuntimeError(f"No ScummVM patches found in {PATCH_DIR}")
    return {"sha256": digest.hexdigest(), "files": files}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--hash-only", action="store_true")
    args = parser.parse_args()
    manifest = patch_manifest()
    print(manifest["sha256"] if args.hash_only else json.dumps(manifest, sort_keys=True))
