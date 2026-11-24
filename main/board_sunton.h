// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include "esp_err.h"
#include "protocol_endpoint.h"

#ifdef __cplusplus
extern "C" {
#endif

esp_err_t sunton_display_init(void);
esp_err_t sunton_touch_init(void);
esp_err_t sunton_sd_mount_readonly(void);
bool sunton_screen_acquire(protocol_screen_t *screen, uint32_t *lock_duration_us);
void sunton_screen_release(void);
esp_err_t sunton_screen_begin_render(uint16_t **pixels);
void sunton_screen_cancel_render(void);
esp_err_t sunton_screen_present(const uint16_t *pixels);
void sunton_input_visualize(uint8_t opcode, const uint8_t *payload, size_t length);

#ifdef __cplusplus
}
#endif
