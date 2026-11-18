// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <stddef.h>
#include <stdint.h>

#define PROTOCOL_MAX_PAYLOAD 2048
#define PROTOCOL_FRAME_OVERHEAD 12

/* Initialize to zero and reset to zero after an incomplete-frame timeout. */
typedef struct {
    uint8_t bytes[PROTOCOL_MAX_PAYLOAD + PROTOCOL_FRAME_OVERHEAD];
    size_t used;
    size_t expected;
} protocol_receiver_t;

typedef enum {
    PROTOCOL_MORE,
    PROTOCOL_FRAME,
    PROTOCOL_BAD_HEADER,
    PROTOCOL_BAD_CRC,
} protocol_result_t;

typedef struct {
    uint8_t opcode;
    uint16_t sequence;
    uint16_t length;
    const uint8_t *payload;
} protocol_frame_t;

/* A returned frame's payload is valid until the next receiver call. */
protocol_result_t protocol_receive_byte(protocol_receiver_t *receiver, uint8_t byte,
                                        protocol_frame_t *frame);
size_t protocol_encode(uint8_t *output, size_t capacity, uint8_t opcode,
                       uint16_t sequence, const uint8_t *payload, size_t length);
uint32_t protocol_crc32(const uint8_t *data, size_t length);
