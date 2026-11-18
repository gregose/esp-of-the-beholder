// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

typedef struct {
    uint8_t bytes[256];
    size_t length;
    size_t offset;
    uint16_t current;
    bool release_pending;
} text_input_t;

#ifdef __cplusplus
extern "C" {
#endif
bool text_input_start(text_input_t *input, const uint8_t *bytes, size_t length);
bool text_input_next(text_input_t *input, uint16_t *character, bool *pressed);
#ifdef __cplusplus
}
#endif
