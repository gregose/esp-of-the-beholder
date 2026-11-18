#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
set -euo pipefail

root_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root_dir"

: "${IDF_PATH:?Source the pinned ESP-IDF export.sh before building}"
: "${PROJECT_SOURCE_REV:?Pass the host worktree commit as PROJECT_SOURCE_REV}"
if [[ ! "$PROJECT_SOURCE_REV" =~ ^[0-9a-f]{40,64}$ ]]; then
    echo "PROJECT_SOURCE_REV must be a 40- or 64-character lowercase commit hash" >&2
    exit 2
fi

source "$IDF_PATH/export.sh" >/dev/null 2>&1
idf_version="$(idf.py --version)"
if [[ "$idf_version" != "ESP-IDF v6.1.1" ]]; then
    echo "Expected ESP-IDF v6.1.1, got: $idf_version" >&2
    exit 2
fi

scummvm_tag="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["scummvm"]["tag"])' config/toolchain.lock.json)"
patch_hash="$(python3 tools/scummvm_patches.py --hash-only)"
SCUMMVM_DIR="${SCUMMVM_DIR:-$HOME/src/scummvm-${scummvm_tag}-${patch_hash}}"
export SCUMMVM_DIR
bash tools/prepare_scummvm.sh

mkdir -p dist
rm -f -- dist/esp-of-the-beholder-sunton.bin dist/esp-of-the-beholder-sunton.json
if [[ -d build ]]; then
    rm -rf -- build
fi
idf.py -B build set-target esp32s3
idf.py -B build build

python tools/merge_image.py \
    --build-dir build \
    --output dist/esp-of-the-beholder-sunton.bin
python tools/write_manifest.py \
    --build-dir build \
    --image dist/esp-of-the-beholder-sunton.bin \
    --source-revision "$PROJECT_SOURCE_REV" \
    --output dist/esp-of-the-beholder-sunton.json
