// SPDX-License-Identifier: GPL-3.0-or-later
#include "protocol_frame.h"

#include <string.h>

static uint16_t read16(const uint8_t *bytes)
{
    return (uint16_t)bytes[0] | ((uint16_t)bytes[1] << 8);
}

static uint32_t read32(const uint8_t *bytes)
{
    return (uint32_t)bytes[0] | ((uint32_t)bytes[1] << 8) |
           ((uint32_t)bytes[2] << 16) | ((uint32_t)bytes[3] << 24);
}

uint32_t protocol_crc32(const uint8_t *data, size_t length)
{
    uint32_t crc = UINT32_MAX;
    for (size_t i = 0; i < length; ++i) {
        crc ^= data[i];
        for (unsigned bit = 0; bit < 8; ++bit) {
            crc = (crc >> 1) ^ (0xedb88320u & (0u - (crc & 1u)));
        }
    }
    return ~crc;
}

protocol_result_t protocol_receive_byte(protocol_receiver_t *receiver, uint8_t byte,
                                        protocol_frame_t *frame)
{
    if (receiver->used == 0) {
        if (byte == 'E') {
            receiver->bytes[receiver->used++] = byte;
        }
        return PROTOCOL_MORE;
    }
    if (receiver->used == 1 && byte != 'B') {
        receiver->used = byte == 'E' ? 1 : 0;
        return PROTOCOL_MORE;
    }
    receiver->bytes[receiver->used++] = byte;
    if (receiver->used == 8) {
        size_t length = read16(receiver->bytes + 6);
        if (receiver->bytes[2] != 1 || length > PROTOCOL_MAX_PAYLOAD) {
            receiver->used = 0;
            receiver->expected = 0;
            return PROTOCOL_BAD_HEADER;
        }
        receiver->expected = length + PROTOCOL_FRAME_OVERHEAD;
    }
    if (!receiver->expected || receiver->used < receiver->expected) {
        return PROTOCOL_MORE;
    }

    size_t length = receiver->expected - PROTOCOL_FRAME_OVERHEAD;
    uint32_t actual = protocol_crc32(receiver->bytes + 2, length + 6);
    uint32_t received = read32(receiver->bytes + 8 + length);
    receiver->used = 0;
    receiver->expected = 0;
    if (actual != received) {
        return PROTOCOL_BAD_CRC;
    }
    frame->opcode = receiver->bytes[3];
    frame->sequence = read16(receiver->bytes + 4);
    frame->length = (uint16_t)length;
    frame->payload = receiver->bytes + 8;
    return PROTOCOL_FRAME;
}

size_t protocol_encode(uint8_t *output, size_t capacity, uint8_t opcode,
                       uint16_t sequence, const uint8_t *payload, size_t length)
{
    if (length > PROTOCOL_MAX_PAYLOAD || capacity < length + PROTOCOL_FRAME_OVERHEAD ||
        (length && !payload)) {
        return 0;
    }
    output[0] = 'E';
    output[1] = 'B';
    output[2] = 1;
    output[3] = opcode;
    output[4] = sequence & 0xff;
    output[5] = sequence >> 8;
    output[6] = length & 0xff;
    output[7] = length >> 8;
    if (length) {
        memcpy(output + 8, payload, length);
    }
    uint32_t checksum = protocol_crc32(output + 2, length + 6);
    for (unsigned i = 0; i < 4; ++i) {
        output[8 + length + i] = checksum >> (8 * i);
    }
    return length + PROTOCOL_FRAME_OVERHEAD;
}
