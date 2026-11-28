// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <stdbool.h>
#include "protocol_frame.h"

typedef struct {
    uint16_t width;
    uint16_t height;
    const uint8_t *pixels;
} protocol_screen_t;

typedef struct {
    void *context;
    bool (*send)(void *context, const uint8_t *bytes, size_t length);
    /* Input must be copied or consumed before returning true. */
    bool (*input)(void *context, uint8_t opcode, const uint8_t *payload, size_t length);
    /* A successful acquisition stays immutable until release_screen. */
    bool (*acquire_screen)(void *context, protocol_screen_t *screen);
    /* Return true only when the compressed data is smaller than the source. */
    bool (*compress_screen)(void *context, const uint8_t *pixels, size_t length,
                            const uint8_t **compressed, size_t *compressed_length);
    void (*release_screen)(void *context);
    /* Runs synchronously before ACK, outside the gameplay input queue. */
    void (*memory_diagnostics)(void *context);
    uint8_t output[PROTOCOL_MAX_PAYLOAD + PROTOCOL_FRAME_OVERHEAD];
    uint8_t payload[PROTOCOL_MAX_PAYLOAD];
    /* Logical touch/mouse surface; injected points outside it are rejected. */
    uint16_t input_width;
    uint16_t input_height;
} protocol_endpoint_t;

/* Largest screenshot dimension the protocol accepts on any board. */
enum { PROTOCOL_MAX_SCREEN_DIMENSION = 1280 };

/* Returns false if the transport fails; rejected requests send an ERROR. */
bool protocol_handle(protocol_endpoint_t *endpoint, const protocol_frame_t *frame);
