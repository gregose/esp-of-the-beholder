#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
set -euo pipefail

root_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
lock_file="$root_dir/config/toolchain.lock.json"
repository="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["scummvm"]["repository"])' "$lock_file")"
revision="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["scummvm"]["commit"])' "$lock_file")"
tag="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["scummvm"]["tag"])' "$lock_file")"
patch_hash="$(python3 "$root_dir/tools/scummvm_patches.py" --hash-only)"
scummvm_dir="${SCUMMVM_DIR:-$HOME/src/scummvm-${tag}-${patch_hash}}"

if [[ ! -d "$scummvm_dir/.git" ]]; then
    if [[ -e "$scummvm_dir" ]]; then
        echo "SCUMMVM_DIR exists but is not a Git checkout: $scummvm_dir" >&2
        exit 2
    fi
    mkdir -p "$(dirname "$scummvm_dir")"
    git clone --depth 1 --branch "$tag" "$repository" "$scummvm_dir"
fi

actual_revision="$(git -C "$scummvm_dir" rev-parse HEAD)"
if [[ "$actual_revision" != "$revision" ]]; then
    echo "Expected ScummVM $revision at $scummvm_dir, found $actual_revision; use a fresh SCUMMVM_DIR." >&2
    exit 2
fi

patch_files=("$root_dir"/patches/scummvm/*.patch)
if [[ ! -e "${patch_files[0]}" ]]; then
    echo "No ScummVM patches found in $root_dir/patches/scummvm" >&2
    exit 2
fi

git_dir="$(git -C "$scummvm_dir" rev-parse --absolute-git-dir)"
patch_state="$git_dir/esp-beholder-patches.sha256"
if [[ -f "$patch_state" ]]; then
    previous_patch_hash="$(cat "$patch_state")"
    if [[ "$previous_patch_hash" != "$patch_hash" ]]; then
        echo "ScummVM patch set changed; use a fresh SCUMMVM_DIR (expected $patch_hash, found $previous_patch_hash)." >&2
        exit 2
    fi
    for patch in "${patch_files[@]}"; do
        git -C "$scummvm_dir" apply --reverse --check "$patch"
    done
else
    if [[ -n "$(git -C "$scummvm_dir" status --porcelain --untracked-files=all)" ]]; then
        echo "ScummVM checkout is not clean; use a fresh pinned checkout: $scummvm_dir" >&2
        exit 2
    fi
    for patch in "${patch_files[@]}"; do
        git -C "$scummvm_dir" apply --check "$patch"
        git -C "$scummvm_dir" apply "$patch"
    done
    printf '%s\n' "$patch_hash" > "$patch_state"
fi

if find "$scummvm_dir/backends/platform/esp32" -path '*/flash_data/games/*' -type f -print -quit | grep -q .; then
    echo "Game data found in the ScummVM source checkout; remove it from this build input." >&2
    exit 2
fi

printf 'Prepared ScummVM %s at %s (patch set %s)\n' "$actual_revision" "$scummvm_dir" "$patch_hash"
