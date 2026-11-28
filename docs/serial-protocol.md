# Serial protocol, version 1

The UART endpoint supports full-panel screenshots and injected touch, key and text. Input behavior merged in [PR #5](https://github.com/gregose/esp-of-the-beholder/pull/5); the issue #4 screenshot implementation and measured evidence are in [build.md](build.md). An ACK alone does not demonstrate game action. Runtime UART is 230400 baud on the issue #4 firmware. Host runtime commands default to `ESP_SERIAL_BAUD` or 230400; flashing independently defaults to `ESPTOOL_BAUD` or 115200. Always match runtime commands to the installed firmware; a lower-rate fallback requires rebuilding firmware to that rate as well as changing the host setting.

## Frame

All multibyte integers are little-endian. A frame is:

| Field | Size | Meaning |
|---|---:|---|
| Magic | 2 | ASCII `EB` |
| Version | 1 | `1` |
| Opcode | 1 | Message type below |
| Sequence | 2 | Request identifier, wraps modulo 65536 |
| Payload length | 2 | Payload bytes, maximum 2048 |
| Payload | 0–2048 | Opcode-specific |
| CRC32 | 4 | IEEE CRC-32 over version through payload; excludes magic and CRC |

The receiver reads by declared length, then verifies CRC. The host decoder can scan raw logs for frames and rejects invalid versions, oversized lengths, truncation, and checksum errors. CRC detects accidental corruption; it is not authentication. One request is in flight at a time. A response echoes the request sequence; a request is considered complete only after its successful ACK. Version 1 does not define retransmission.

## Opcodes

| Opcode | Direction | Payload |
|---|---|---|
| `0x10 SCREENSHOT_REQUEST` | host → device | empty; request legacy uncompressed RGB565 |
| `0x11 SCREENSHOT_COMPRESSED_REQUEST` | host → device | empty; request zlib when the encoded full frame is smaller than raw |
| `0x12 MEMORY` | host → device | empty; log one heap checkpoint in the serial task, then ACK |
| `0x20 TOUCH` | host → device | `<BHH>`: action, x, y. Action `0` down, `1` move, `2` up; coordinates are in the board's logical screen space and must be below `board_display_size()` (Sunton 800×480; Waveshare ESP32-P4-WIFI6-Touch-LCD-5 1280×720 landscape). Out-of-range points are rejected as invalid payload. |
| `0x21 KEY` | host → device | `<BH>`: pressed (`0`/`1`), pinned ScummVM `Common::KeyCode` value (1–356). Enter is 13, Backspace 8, Escape 27; letter keycodes use lowercase ASCII. |
| `0x22 TEXT` | host → device | 1–256 UTF-8 bytes in the Basic Multilingual Plane; supported controls are Backspace, Tab, LF, CR and Escape. Other controls and supplementary characters are rejected. |
| `0x23 MOUSE` | host → device | `<BBHH>`: action (`0` down, `1` move, `2` up), button (`0` left, `1` right), x, y. Same board screen coordinates and bounds as TOUCH. |
| `0x80 ACK` | device → host | status byte; `0` means accepted |
| `0x81 ERROR` | device → host | error code/detail; sequence echoes the request |
| `0x90 SCREENSHOT_BEGIN` | device → host | `<HHBII>`: width, height, format (`1` = raw RGB565 little-endian, `2` = one zlib stream of RGB565 little-endian), encoded byte count, decoded-image CRC32 |
| `0x91 SCREENSHOT_CHUNK` | device → host | `<I>` encoded-data offset followed by bytes; maximum data is 2044 bytes |
| `0x92 SCREENSHOT_END` | device → host | empty; sequence echoes the screenshot request |

Screenshot dimensions must be nonzero and at most 1280 in each dimension (the board's logical size: 800×480 Sunton, 1280×720 Waveshare P4); format `1` byte count must equal `width × height × 2`. For format `2`, the encoded count is bounded and decompression must produce exactly `width × height × 2` bytes from one complete zlib stream. In both formats, chunks must be contiguous, in order, and exactly fill the declared encoded byte count. The decoder verifies the CRC-32 of the complete decoded image before conversion to PNG or BMP (selected by the output suffix) in SBX. A missing, reordered, oversized, malformed, truncated, or corrupt transfer is an error, not a successful capture.

Human-readable boot/runtime logs may share the UART. Host monitor captures the raw byte stream; the SBX decoder extracts complete frames and ignores log bytes. `tools.host_device screenshot` requests compressed format by default; `--raw` uses opcode `0x10` for diagnostics. If older firmware rejects opcode `0x11` with unsupported-opcode error `3`, the host retries once with `0x10`. On the issue #4 firmware, compression is one bounded zlib stream and raw is sent whenever compression is not smaller. Existing raw request/format remains available.

The current endpoint returns one-byte error codes `1` for invalid payload, `2` when the screen, input consumer or memory diagnostics callback is unavailable, and `3` for an unsupported opcode. Input is acknowledged only after it is accepted into the device input queue. A screenshot copies the board's full logical screen (on the Waveshare P4, the displayed landscape shadow before rotation) to an owned PSRAM snapshot under the display lock, then releases the lock before encoding and sending; the transfer no longer retains the live framebuffer. The serial mutex is acquired per frame rather than for the whole transfer, so a log can be delayed by an individual frame. The device emits capture, copy/lock, compression, and before/after heap measurements. Physical input was observed to move the game during capture, but serial input requests are processed by the same synchronous endpoint as screenshots and are deferred until the transfer finishes. In an experimental build, all 15 injected down/up pairs sent during capture were acknowledged after `SCREENSHOT_END`. Physical panel stability remains unresolved; a validated framebuffer does not prove correct scanout.

`MEMORY` runs synchronously outside the gameplay input queue and emits `memory: requested` log lines before ACK. It does not schedule future walks or return structured measurements; `tools.host_device memory --port "$PORT" --log-output captures/memory.raw` records the raw logs and reply. Nonempty payloads return error `1`; older firmware returns error `3` with no host fallback. An explicit walk can still contend for heap locks and serial time. See [on-demand diagnostics](build.md#on-demand-memory-diagnostics-41) for metrics, safety gates and off-device validation limits.

On the issue #4 image, ten complete CRC-validated captures at 230400 baud took 1.920–5.215 seconds from request to decoded artifact (median 4.779 seconds; nearest-rank p95 5.215 seconds); nine exceeded two seconds. The 1.920-second result was a highly compressible 6,795-byte save prompt. Representative character/dungeon frames took 4.78–5.21 seconds. Later repeated captures brought the 230400 result to 16 validated of 17 attempts; a subsequent 15-attempt follow-up on the same image produced five of five valid dialog, one of five valid dungeon with physical input, and three of five valid dungeon without touch. The game was under attack even without touch. At 460800, 18 of 23 attempts validated; valid captures were faster, but five were rejected for transfer integrity. The baud samples used different firmware images and unequal scenes/sample counts, so the rate comparison is not controlled. Greg subsequently accepted approximately 4–5 seconds for a complete full-frame capture if the selected UART rate is reliable; this supersedes the original 1–2 second target. The current 230400 setting is a cautious choice, not a reliable-transfer guarantee; the transfer-loss bug is tracked in [issue #28](https://github.com/gregose/esp-of-the-beholder/issues/28). See [build.md](build.md) for the developer commands, experimental candidates, per-scene CRCs, firmware hashes, physical observations and timing detail. No protocol retransmission is defined; recapture a rejected stream using fresh output filenames rather than using its raw frame dump, sidecar or an older BMP as proof of success.

The ScummVM backend emits KEY down/up events with an ASCII value for ASCII keycodes (and keypad digits/Enter); other keys have ASCII zero. TEXT expands into ordered down/up pairs, with uppercase ASCII mapped to lowercase keycodes plus Shift and the original character in the ASCII field. LF becomes Enter. Non-ASCII BMP characters are passed in the 16-bit character field with an invalid physical keycode; individual games may not support them. ACK confirms queueing, not that the game accepted or displayed the input.

## Mouse buttons and touchscreen gestures

TOUCH remains an immediate **left-button** event stream, byte-for-byte compatible
with earlier version-1 firmware and clients. MOUSE adds explicit right-button
down/up events without changing TOUCH, KEY, TEXT or the frame version. A move
becomes `EVENT_MOUSEMOVE` regardless of its button field; callers must pair each
down with an up of the same button. Invalid actions, buttons, lengths and panel
coordinates return error `1`; unavailable/full input queues return `2`. Older
firmware returns unsupported-opcode error `3` for MOUSE.

Both streams bypass physical gesture recognition and map panel coordinates through
the current game scaling (or use panel coordinates directly for the ScummVM
overlay). While a game is running, points in the side (or any future top/bottom)
borders clamp to the nearest game edge column or row; points outside the panel are
rejected. MOUSE right down/up becomes ScummVM `EVENT_RBUTTONDOWN/UP`. For example:

```sh
python -m tools.host_device tap --port "$PORT" --baud 115200 \
  --button right --log-output captures/right-click.raw 572 44
```

`tap` defaults to `--button left` and still sends two TOUCH frames; `--button right`
sends two MOUSE frames. ACKs and `input source=injected ... button=right` logs prove
queueing/consumption, not a successful attack or physical touch recognition.

The GT911 physical path reads all contacts with tracking IDs. The first finger
down is authoritative: it emits left down immediately at its position (within the
20 ms polling cadence), left moves while it moves, and left up at its last position
when it lifts. Extra fingers are ignored and never produce a right click. If the
first finger lifts while others remain, the press is released and nothing new
starts until all fingers are up. There is no two-finger right click, long-press
attack, persistent click mode or coordinate-specific inversion; on the device,
right-button input comes only from `0x23 MOUSE`. Events are retried, rather
than dropped, under input-queue pressure, so a release cannot be silently lost
there.

The recogniser lives in `main/touch_gesture.c`; `tests/test_touch_gesture.py`
exercises the production C state machine without hardware. Game-level touch rules (tap, long-press, held
arrows) live in the engine; see [touch controls](touch-controls.md).

During an engine-drawn text-entry prompt (#9), the physical path keeps these
first-contact semantics. Entering or leaving the prompt releases a press that is
still held and ignores contacts until all fingers lift. The injected TOUCH and
MOUSE streams bypass this physical state machine and cannot verify
multi-contact ownership. KEY and TEXT remain available.
See [touch keyboard](touch-keyboard.md#backend-touch-mode).
