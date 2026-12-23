// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include "audio_output.h"
#include "esp_err.h"
#include "protocol_endpoint.h"

#ifdef __cplusplus
extern "C" {
#endif

esp_err_t board_display_init(void);
esp_err_t board_touch_init(void);
/* Mounts the microSD card at /sdcard. The firmware writes only below
 * /sdcard/beholder (save_storage.h); games/ stays read-only. */
esp_err_t board_sd_mount(void);
bool board_screen_acquire(protocol_screen_t *screen, uint32_t *lock_duration_us);
void board_screen_release(void);
void board_input_visualize(uint8_t opcode, const uint8_t *payload, size_t length);
/* Starts the board speaker output, or returns NULL for the silent mixer. Only
 * boards that support CONFIG_BEHOLDER_AUDIO implement it. */
const audio_sink_t *board_audio_open(void);

#ifdef __cplusplus
}
#endif
