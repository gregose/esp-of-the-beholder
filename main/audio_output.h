// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "esp_err.h"

#ifdef __cplusplus
extern "C" {
#endif

// The boundary every board's audio output implements: it consumes interleaved
// signed 16-bit stereo PCM at sample_rate. Boards open it with
// board_audio_open() (board.h).
typedef struct {
    const char *name;
    uint32_t sample_rate;
    // Blocks the sink can hold before write() blocks; bounds late-block detection.
    uint32_t queue_blocks;
    // The sink drives a single speaker, so the mixer downmixes before writing.
    bool mono;
    void *ctx;
    // Blocks until the bytes are queued or timeout_ms elapses; paces the mixer.
    esp_err_t (*write)(void *ctx, const int16_t *stereo, size_t bytes, size_t *written,
                       uint32_t timeout_ms);
    // Returns and clears the number of hardware underruns since the last call.
    uint32_t (*take_underruns)(void *ctx);
    // Sets the output gain in dB (0 is full scale); NULL when the sink has no
    // volume control. Called from the game task, concurrently with write().
    esp_err_t (*set_volume_db)(void *ctx, int db);
    // Digital gain in 0.5 dB units that the sink applies after write(), so
    // the mixer can count samples it pushes past full scale; NULL means none.
    int (*digital_gain_half_db)(void *ctx);
} audio_sink_t;

#ifdef __cplusplus
}
#endif
