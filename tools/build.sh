#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
set -euo pipefail

root_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root_dir"

: "${IDF_PATH:?Source the pinned ESP-IDF export.sh before building}"
: "${PROJECT_SOURCE_REV:?Pass the host worktree commit as PROJECT_SOURCE_REV}"
: "${PROJECT_VENDOR_DIRTY_PATHS_JSON:?Pass host-derived ScummVM dirty paths as JSON}"
if [[ ! "$PROJECT_SOURCE_REV" =~ ^[0-9a-f]{40,64}$ ]]; then
    echo "PROJECT_SOURCE_REV must be a 40- or 64-character lowercase commit hash" >&2
    exit 2
fi
python3 -c 'import json,sys; paths=json.loads(sys.argv[1]); assert isinstance(paths,list) and all(isinstance(p,str) for p in paths)' "$PROJECT_VENDOR_DIRTY_PATHS_JSON"

source "$IDF_PATH/export.sh" >/dev/null 2>&1
idf_version="$(idf.py --version)"
if [[ "$idf_version" != "ESP-IDF v6.1.1" ]]; then
    echo "Expected ESP-IDF v6.1.1, got: $idf_version" >&2
    exit 2
fi

SCUMMVM_DIR="$root_dir/third_party/scummvm"
if [[ ! -f "$SCUMMVM_DIR/backends/platform/esp32/components/scummvm/CMakeLists.txt" ]]; then
    echo "Expected vendored ScummVM source at $SCUMMVM_DIR" >&2
    exit 2
fi
export SCUMMVM_DIR

board="${BOARD:-sunton}"
case "$board" in
    sunton)
        target=esp32s3
        sdkconfig_defaults="$root_dir/sdkconfig.defaults"
        artifact="dist/esp-of-the-beholder-sunton"
        ;;
    waveshare-esp32-p4-wifi6-touch-lcd-5)
        target=esp32p4
        sdkconfig_defaults="$root_dir/sdkconfig.defaults.waveshare-esp32-p4-wifi6-touch-lcd-5"
        artifact="dist/esp-of-the-beholder-waveshare-esp32-p4-wifi6-touch-lcd-5"
        ;;
    *)
        echo "BOARD must be sunton or waveshare-esp32-p4-wifi6-touch-lcd-5, got: $board" >&2
        exit 2
        ;;
esac

build_profile="${BUILD_PROFILE:-debug}"
case "$build_profile" in
    debug) ;;
    performance) sdkconfig_defaults+=";$root_dir/sdkconfig.performance" ;;
    *)
        echo "BUILD_PROFILE must be debug or performance, got: $build_profile" >&2
        exit 2
        ;;
esac
echo "Build profile: $build_profile"
echo "Board: $board; target: $target"

project_args=()
if [[ "${WEB_INSTALLER:-}" == 1 ]]; then
    if [[ "$target" != esp32p4 || "$build_profile" != debug ]]; then
        echo "The web installer requires the Waveshare board and debug profile" >&2
        exit 2
    fi
    sdkconfig_defaults+=";$root_dir/sdkconfig.web-installer"
    project_args=(-D "PROJECT_VER=installer1-${PROJECT_SOURCE_REV:0:16}")
fi

mkdir -p dist
rm -f -- "$artifact.bin" "$artifact.json"
if [[ -d build ]]; then
    rm -rf -- build
fi
idf.py -B build -D "SDKCONFIG=$root_dir/build/sdkconfig" \
    -D "SDKCONFIG_DEFAULTS=$sdkconfig_defaults" -D "BOARD=$board" "${project_args[@]}" set-target "$target"
idf.py -B build build

python tools/merge_image.py \
    --build-dir build \
    --output "$artifact.bin"
python tools/write_manifest.py \
    --board "$board" \
    --build-dir build \
    --image "$artifact.bin" \
    --source-revision "$PROJECT_SOURCE_REV" \
    --vendor-dirty-paths-json "$PROJECT_VENDOR_DIRTY_PATHS_JSON" \
    --output "$artifact.json"
