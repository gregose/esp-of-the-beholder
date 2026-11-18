// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

typedef struct {
    uint8_t opcode;
    uint16_t length;
    bool physical;
    uint8_t payload[256];
} device_input_event_t;

#ifdef __cplusplus
extern "C" {
#endif

bool device_submit_input(uint8_t opcode, const uint8_t *payload, size_t length, bool physical);
bool device_poll_input(device_input_event_t *event);
bool device_start(void);

#ifdef __cplusplus
}
#endif
