// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include "esp_err.h"
#include "protocol_endpoint.h"

esp_err_t sunton_display_init(void);
esp_err_t sunton_touch_init(void);
esp_err_t sunton_sd_smoke(void);
bool sunton_screen_acquire(protocol_screen_t *screen);
void sunton_screen_release(void);
void sunton_input_visualize(uint8_t opcode, const uint8_t *payload, size_t length);
