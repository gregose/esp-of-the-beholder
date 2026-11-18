// SPDX-License-Identifier: GPL-3.0-or-later
#include "text_input.h"

#include <string.h>

bool text_input_start(text_input_t *input, const uint8_t *bytes, size_t length)
{
    if (!length || length > sizeof(input->bytes) || input->offset < input->length ||
        input->release_pending) {
        return false;
    }
    memcpy(input->bytes, bytes, length);
    input->length = length;
    input->offset = 0;
    return true;
}

bool text_input_next(text_input_t *input, uint16_t *character, bool *pressed)
{
    if (input->release_pending) {
        input->release_pending = false;
        *character = input->current;
        *pressed = false;
        return true;
    }
    if (input->offset == input->length) return false;
    uint8_t lead = input->bytes[input->offset++];
    uint16_t value = lead;
    unsigned continuation = 0;
    if (lead >= 0xe0) {
        value = lead & 0x0f;
        continuation = 2;
    } else if (lead >= 0xc0) {
        value = lead & 0x1f;
        continuation = 1;
    }
    while (continuation--) {
        value = (value << 6) | (input->bytes[input->offset++] & 0x3f);
    }
    input->current = value == '\n' ? '\r' : value;
    input->release_pending = true;
    *character = input->current;
    *pressed = true;
    return true;
}
