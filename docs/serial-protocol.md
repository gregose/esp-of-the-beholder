# Serial protocol, version 1

The UART endpoint supports screenshots and injected touch, key and text. On image `6f650db4ee3784f7399d4e38d818580ad03b42d63de753cbc42ee0ee89cff510`, injected text and Enter completed character entry, and touch plus keyboard input reached the dungeon. This was merged in [PR #5](https://github.com/gregose/esp-of-the-beholder/pull/5); see [build.md](build.md) for image-specific evidence and limits. An ACK alone does not demonstrate game action. The firmware console remains at 115200 baud; the host tool's `ESPTOOL_BAUD` environment default is convenient for flashing but must not be used for serial capture unless it matches the firmware.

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
| `0x10 SCREENSHOT_REQUEST` | host → device | empty |
| `0x20 TOUCH` | host → device | `<BHH>`: action, x, y. Action `0` down, `1` move, `2` up; coordinates are 0–799, 0–479 in Sunton screen space. |
| `0x21 KEY` | host → device | `<BH>`: pressed (`0`/`1`), pinned ScummVM `Common::KeyCode` value (1–356). Enter is 13, Backspace 8, Escape 27; letter keycodes use lowercase ASCII. |
| `0x22 TEXT` | host → device | 1–256 UTF-8 bytes in the Basic Multilingual Plane; supported controls are Backspace, Tab, LF, CR and Escape. Other controls and supplementary characters are rejected. |
| `0x80 ACK` | device → host | status byte; `0` means accepted |
| `0x81 ERROR` | device → host | error code/detail; sequence echoes the request |
| `0x90 SCREENSHOT_BEGIN` | device → host | `<HHBII>`: width, height, pixel format (`1` = RGB565 little-endian), total byte count, image CRC32 |
| `0x91 SCREENSHOT_CHUNK` | device → host | `<I>` byte offset followed by pixel bytes; maximum pixel data is 2044 bytes |
| `0x92 SCREENSHOT_END` | device → host | empty; sequence echoes the screenshot request |

Screenshot dimensions must be nonzero and at most 800×480; total size must equal `width × height × 2`. Chunks must be contiguous, in order, and exactly fill the declared image. The receiver verifies the image CRC before conversion to BMP in SBX. A missing, reordered, oversized, or corrupt transfer is an error, not a successful capture.

Human-readable boot/runtime logs may share the UART. Host monitor captures the raw byte stream; the SBX decoder extracts complete frames and ignores log bytes. Version 1 uses uncompressed RGB565 and bounded chunks to avoid extra dependencies. Full 800×480 RGB565 captures took 68.060 and 68.040 seconds at 115200 baud; the payload's 8N1 wire-time lower bound is 66.7 seconds.

The current endpoint returns one-byte error codes `1` for invalid payload, `2` when the screen or input consumer is unavailable, and `3` for an unsupported opcode. Input is acknowledged only after it is accepted into the device input queue. A screenshot freezes the framebuffer and serial log output for the transfer; the device emits its elapsed time and before/after free-heap figures after the end frame.

The ScummVM backend emits KEY down/up events with an ASCII value for ASCII keycodes (and keypad digits/Enter); other keys have ASCII zero. TEXT expands into ordered down/up pairs, with uppercase ASCII mapped to lowercase keycodes plus Shift and the original character in the ASCII field. LF becomes Enter. Non-ASCII BMP characters are passed in the 16-bit character field with an invalid physical keycode; individual games may not support them. ACK confirms queueing, not that the game accepted or displayed the input.
