# ScummVM downstream modifications

This dated record supplements the ScummVM subtree commits and is kept outside
the vendored source so source archives retain the notices. Each entry names
the affected paths and reason; upstream notices and bundled-component terms
remain in `third_party/scummvm`.

## 2026-11-23

- `third_party/scummvm/configure`,
  `third_party/scummvm/backends/platform/esp32/esp32.mk`,
  `third_party/scummvm/backends/platform/esp32/components/scummvm/CMakeLists.txt`,
  `third_party/scummvm/backends/platform/esp32/components/scummvm/idf_component.yml`:
  add the Sunton ESP32-S3/Kyra build configuration, required POSIX filesystem
  and null mixer sources, IDF component metadata, and engine build settings.
- `third_party/scummvm/base/commandLine.cpp`: allow recursive auto-detection
  only on ESP builds and pass the detected game's directory to the engine.
- `third_party/scummvm/engines/kyra/gui/gui_eob.cpp`: stop at the first key
  down event so queued text input preserves character order.
- `third_party/scummvm/backends/platform/esp32/components/scummvm/CMakeLists.txt`:
  keep ScummVM generated configuration, objects, and archives under the project
  build directory rather than modifying the vendored source during builds, and
  create the configured output directory before ESP-IDF validates include paths.

The import and first three changes are separate `scummvm:` commits. The
out-of-source build adjustment is a separate integration change. Update this
record whenever a downstream vendor change is added or revised.
