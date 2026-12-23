# SPDX-License-Identifier: GPL-3.0-or-later
"""Stage a fresh static guide and a separate, verified Waveshare installer."""

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from tools.host_device import load_manifest
from tools.write_manifest import ROOT, source_tree_sha256, scummvm_source_tree_sha256

BOARD = "waveshare-esp32-p4-wifi6-touch-lcd-5"
APP = 0x10000
DATA = 0xC10000
END = DATA + 0x800000
WRITE_BLOCK = 0x4000
ASSETS = {
    "index.html", "style.css", "eye.svg", "panel.svg", "dungeon.png", "iron.png", "stone.png",
    "jacquard-24-latin-400-normal.woff2", "jersey-25-latin-400-normal.woff2",
    "installer.js", "licenses.txt",
}
OFFSETS = [
    ("0x2000", "bootloader.bin"),
    ("0x8000", "partition-table.bin"),
    ("0x10000", "esp_of_the_beholder.bin"),
    ("0xc10000", "scummdata.bin"),
]
FORBIDDEN = re.compile(
    rb"/Users/|/home/[^/ ]+/|/github/workspace/|/home/runner/|\.git/config|"
    rb"-----BEGIN [A-Z ]*PRIVATE KEY-----|gh[pousr]_[A-Za-z0-9]{30}|github_pat_|"
    rb"AKIA[A-Z0-9]{16}|\.raw\x00"
)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def check_layout(table):
    sys.path.insert(0, str(Path(os.environ["IDF_PATH"]) / "components/partition_table"))
    from gen_esp32part import PartitionTable

    parts = PartitionTable.from_binary(table)
    parts.verify()
    require([(p.name, p.type, p.subtype, p.offset, p.size, p.encrypted, p.readonly)
             for p in parts] == [
        ("nvs", 1, 2, 0x9000, 0x6000, False, False),
        ("factory", 0, 0, APP, DATA - APP, False, False),
        ("scummdata", 1, 0x83, DATA, END - DATA, False, False),
    ], "Unexpected Waveshare partition map")


def check_segments(image, app, table, data):
    require(len(image) == END and len(data) == END - DATA and len(table) == 0xc00,
            "Incomplete or oversized merged layout")
    require(0 < len(app) and (len(app) + WRITE_BLOCK - 1) // WRITE_BLOCK * WRITE_BLOCK <= DATA - APP,
            "App does not fit the factory partition")
    for offset, segment in [(0x8000, table), (APP, app), (DATA, data)]:
        require(image[offset:offset + len(segment)] == segment, "Mismatched merged segment")
    for start, stop in [(0, 0x2000), (0x8c00, APP), (APP + len(app), DATA)]:
        require(image.count(b"\xff", start, stop) == stop - start, "Unexpected merged gap data")


def payload_name(release, key):
    return f"esp-of-the-beholder-{release}-{key}.bin"


def firmware(revision, release):
    build = ROOT / "build"
    stem = ROOT / "dist" / f"esp-of-the-beholder-{BOARD}"
    meta = load_manifest(stem.with_suffix(".bin"), stem.with_suffix(".json"), BOARD)
    lock = json.loads((ROOT / "config/toolchain.lock.json").read_text())
    require(re.fullmatch(r"[0-9a-f]{40}", revision) and meta["source_revision"] == revision
            and meta["source_tree_sha256"] == source_tree_sha256()
            and meta["scummvm"] == {**lock["scummvm"], "dirty": False, "dirty_paths": [],
                                    "source_tree_sha256": scummvm_source_tree_sha256()}
            and meta["esp_idf"] == lock["esp_idf"] and meta["flash"]["configured_size"] == "32MB"
            and meta["image"]["flash_offsets"] == [
                {"offset": offset, "image": name} for offset, name in OFFSETS],
            "Rebuild from clean, matching sources with the locked toolchain")
    config = set((build / "sdkconfig").read_text().splitlines())
    require({"CONFIG_COMPILER_OPTIMIZATION_DEBUG=y", "CONFIG_COMPILER_OPTIMIZATION_ASSERTIONS_ENABLE=y",
             "CONFIG_ESP32P4_REV_MIN_300=y", "CONFIG_ESPTOOLPY_FLASHSIZE_32MB=y",
             "# CONFIG_BOOTLOADER_COMPILE_TIME_DATE is not set"} <= config,
            "Expected the web installer debug configuration")
    image = stem.with_suffix(".bin").read_bytes()
    app = (build / "esp_of_the_beholder.bin").read_bytes()
    table = (build / "partition_table/partition-table.bin").read_bytes()
    data = (build / "scummdata.bin").read_bytes()
    check_layout(table)
    check_segments(image, app, table, data)
    require(revision.encode() + b"\0" in app, "Missing build revision in app")
    engine = (ROOT / "third_party/scummvm/dists/engine-data/kyra.dat").read_bytes()
    compatibility = {
        "saveFormat": 1, "boot": sha(image[0x2000:0x8000]), "layout": sha(table),
        "engine": sha(engine),
    }
    compatibility["id"] = sha(":".join(map(str, compatibility.values())).encode())
    payloads = {"app": app, "install": image}
    manifest = {
        "format": 1, "board": BOARD, "target": "esp32p4", "profile": "debug",
        "revision": revision, "release": release, "compatibility": compatibility,
        "files": {key: {"path": payload_name(release, key), "offset": offset, "size": len(payloads[key]),
                        "sha256": sha(payloads[key])} for key, offset in (("app", APP), ("install", 0))},
    }
    return manifest, payloads


def check_site(directory, names):
    paths = list(directory.rglob("*"))
    require(not directory.is_symlink() and not any(p.is_symlink() for p in paths),
            "Links are not permitted in a site")
    files = [p for p in paths if not p.is_dir()]
    require({p.relative_to(directory).as_posix() for p in files} == names, "Unexpected site file")
    total = 0
    for path in files:
        require(path.is_file() and path.stat().st_nlink == 1, f"Invalid site file: {path.name}")
        contents = path.read_bytes()
        require(contents and not FORBIDDEN.search(contents), f"Empty or sensitive file: {path.name}")
        total += len(contents)
    require(total < 40_000_000, "Unexpected site size")
    print(f"{directory.name}: {total} bytes, {len(files)} files")


def encode(value):
    return (json.dumps(value, indent=2) + "\n").encode()


def main():
    revision = os.environ["PROJECT_SOURCE_REV"]
    release = os.environ["PROJECT_RELEASE_TAG"]
    match = re.fullmatch(r"fw-(\d{8})-([0-9a-f]{12})", release)
    require(match and match[2] == revision[:12], "PROJECT_RELEASE_TAG must be fw-YYYYMMDD-<first 12 of revision>")
    datetime.strptime(match[1], "%Y%m%d")
    manifest, payloads = firmware(revision, release)
    web = ROOT / "web"
    dist = ROOT / "dist"
    work = dist / "web-tools"
    work.mkdir()
    for path in [*web.glob("*.js"), web / "package.json", web / "package-lock.json"]:
        (work / path.name).write_bytes(path.read_bytes())
    subprocess.run(["npm", "ci", "--ignore-scripts", "--no-audit", "--no-fund"], cwd=work, check=True)
    modules = work / "node_modules"
    bundle = [modules / ".bin/esbuild", "--bundle", "--target=es2022", "--format=esm",
              "--loader:.wasm=binary", "--external:fs", "--external:path"]
    subprocess.run([*bundle, "main.js", "--minify", "--outfile=installer.js"], cwd=work, check=True)
    subprocess.run([*bundle, "test.js", "--external:node:*", "--outfile=checks.js"], cwd=work, check=True)
    licenses = [
        web / "notices.txt", modules / "esptool-js/LICENSE", modules / "@noble/hashes/LICENSE",
        modules / "pako/LICENSE",
        modules / "pako/lib/zlib/README",
        modules / "atob-lite/LICENSE.md",
        ROOT / "managed_components/joltwallet__littlefs/src/littlefs/LICENSE.md",
        web / "fonts-OFL.txt",
    ]
    assets = {name: (web / name).read_bytes() for name in ASSETS - {"installer.js", "licenses.txt"}}
    assets["installer.js"] = (work / "installer.js").read_bytes()
    assets["licenses.txt"] = b"\n\n".join(path.read_bytes() for path in licenses)
    folder = f"firmware/{revision}"
    binary_files = {f"{folder}/{manifest['files'][key]['path']}": value for key, value in payloads.items()}
    binary_files[f"{folder}/manifest.json"] = encode(manifest)
    binary_files["GPL.txt"] = (ROOT / "third_party/scummvm/COPYING").read_bytes()
    readme = (web / "install.txt").read_text(encoding="utf-8")
    require("{tag}" in readme and "{" not in readme.replace("{tag}", ""), "install.txt needs only {tag} placeholders")
    binary_files["install.txt"] = readme.replace("{tag}", release).encode()
    components = ROOT / "managed_components"
    notices = [(ROOT / "THIRD_PARTY_NOTICES.md").read_bytes(), Path(os.environ["IDF_PATH"], "LICENSE").read_bytes()]
    for name in ("espressif__cmake_utilities/license.txt", "georgik__ogg/ogg/COPYING",
                 "espressif__esp_codec_dev/LICENSE", "espressif__i2c_bus/license.txt",
                 "espressif__libpng/LICENSE", "espressif__libpng/libpng/LICENSE",
                 "espressif__zlib/LICENSE", "espressif__zlib/zlib/LICENSE", "joltwallet__littlefs/LICENSE",
                 "joltwallet__littlefs/src/littlefs/LICENSE.md", "waveshare__esp_lcd_hx8394/license.txt"):
        notices.append(name.encode() + b"\n" + (components / name).read_bytes())
    binary_files["firmware-notices.txt"] = b"\n\n".join(notices)
    for name, files, pointer in [
        ("guide", assets, {"channel": "guide"}),
        ("installer", {**assets, **binary_files}, {"channel": "installer", "revision": revision,
                                                  "sha256": sha(binary_files[f"{folder}/manifest.json"]),
                                                  "release": release}),
    ]:
        directory = dist / name
        directory.mkdir()
        for filename, contents in {**files, "latest.json": encode(pointer)}.items():
            path = directory / filename
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(contents)
        check_site(directory, set(files) | {"latest.json"})
    # Mirror Actions' archive root for the picker test, outside both upload trees.
    shutil.make_archive(str(work / "installer"), "zip", dist / "installer")
    subprocess.run(["node", "--test", "checks.js"], cwd=work, check=True)


if __name__ == "__main__":
    main()
