// SPDX-License-Identifier: GPL-3.0-or-later
#include "protocol_endpoint.h"

#include <string.h>

enum {
    SCREENSHOT = 0x10, COMPRESSED_SCREENSHOT = 0x11, MEMORY = 0x12,
    TOUCH = 0x20, KEY = 0x21, TEXT = 0x22, MOUSE = 0x23,
    ACK = 0x80, ERROR = 0x81, BEGIN = 0x90, CHUNK = 0x91, END = 0x92,
    INVALID = 1, NOT_READY = 2, UNSUPPORTED = 3,
    PIXEL_RGB565 = 1, PIXEL_ZLIB_RGB565 = 2,
};

static void put16(uint8_t *p, uint16_t value)
{
    p[0] = value;
    p[1] = value >> 8;
}

static void put32(uint8_t *p, uint32_t value)
{
    for (unsigned i = 0; i < 4; ++i) {
        p[i] = value >> (8 * i);
    }
}

static bool send_frame(protocol_endpoint_t *endpoint, uint8_t opcode, uint16_t sequence,
                       const uint8_t *payload, size_t length)
{
    size_t size = protocol_encode(endpoint->output, sizeof(endpoint->output),
                                  opcode, sequence, payload, length);
    return size && endpoint->send && endpoint->send(endpoint->context, endpoint->output, size);
}

static bool error(protocol_endpoint_t *endpoint, uint16_t sequence, uint8_t code)
{
    return send_frame(endpoint, ERROR, sequence, &code, 1);
}

static bool valid_utf8(const uint8_t *p, size_t length)
{
    for (size_t i = 0; i < length;) {
        uint8_t lead = p[i++];
        if ((lead < 0x20 && lead != 8 && lead != 9 && lead != 10 &&
             lead != 13 && lead != 27) || lead == 0x7f) {
            return false;
        }
        if (lead < 0x80) {
            continue;
        }
        unsigned count;
        uint32_t code;
        uint32_t minimum;
        if (lead >= 0xc2 && lead <= 0xdf) {
            count = 1; code = lead & 0x1f; minimum = 0x80;
        } else if (lead >= 0xe0 && lead <= 0xef) {
            count = 2; code = lead & 0x0f; minimum = 0x800;
        } else {
            return false;
        }
        if (count > length - i) {
            return false;
        }
        while (count--) {
            uint8_t next = p[i++];
            if ((next & 0xc0) != 0x80) {
                return false;
            }
            code = (code << 6) | (next & 0x3f);
        }
        if (code < minimum || (code >= 0xd800 && code <= 0xdfff)) {
            return false;
        }
    }
    return true;
}

static bool screenshot(protocol_endpoint_t *endpoint, uint16_t sequence, bool allow_compression)
{
    protocol_screen_t screen = {0};
    if (!endpoint->acquire_screen || !endpoint->release_screen ||
        !endpoint->acquire_screen(endpoint->context, &screen)) {
        return error(endpoint, sequence, NOT_READY);
    }
    bool ok = false;
    if (!screen.pixels || !screen.width || screen.width > PROTOCOL_MAX_SCREEN_DIMENSION ||
        !screen.height || screen.height > PROTOCOL_MAX_SCREEN_DIMENSION) {
        ok = error(endpoint, sequence, INVALID);
        goto release;
    }
    uint32_t total = (uint32_t)screen.width * screen.height * 2;
    uint32_t checksum = protocol_crc32(screen.pixels, total);
    const uint8_t *pixels = screen.pixels;
    uint32_t transfer_total = total;
    uint8_t pixel_format = PIXEL_RGB565;
    if (allow_compression && endpoint->compress_screen) {
        const uint8_t *compressed = NULL;
        size_t compressed_length = 0;
        if (endpoint->compress_screen(endpoint->context, screen.pixels, total,
                                      &compressed, &compressed_length) &&
            compressed && compressed_length > 0 && compressed_length < total) {
            pixels = compressed;
            transfer_total = compressed_length;
            pixel_format = PIXEL_ZLIB_RGB565;
        }
    }
    uint8_t ack = 0;
    put16(endpoint->payload, screen.width);
    put16(endpoint->payload + 2, screen.height);
    endpoint->payload[4] = pixel_format;
    put32(endpoint->payload + 5, transfer_total);
    put32(endpoint->payload + 9, checksum);
    if (!send_frame(endpoint, ACK, sequence, &ack, 1) ||
        !send_frame(endpoint, BEGIN, sequence, endpoint->payload, 13)) {
        goto release;
    }
    for (uint32_t offset = 0; offset < transfer_total;) {
        size_t length = transfer_total - offset;
        if (length > PROTOCOL_MAX_PAYLOAD - 4) {
            length = PROTOCOL_MAX_PAYLOAD - 4;
        }
        put32(endpoint->payload, offset);
        memcpy(endpoint->payload + 4, pixels + offset, length);
        if (!send_frame(endpoint, CHUNK, sequence, endpoint->payload, length + 4)) {
            goto release;
        }
        offset += length;
    }
    ok = send_frame(endpoint, END, sequence, NULL, 0);
release:
    endpoint->release_screen(endpoint->context);
    return ok;
}

bool protocol_handle(protocol_endpoint_t *endpoint, const protocol_frame_t *frame)
{
    const uint8_t *p = frame->payload;
    size_t n = frame->length;
    if (frame->opcode == SCREENSHOT) {
        return n ? error(endpoint, frame->sequence, INVALID) :
               screenshot(endpoint, frame->sequence, false);
    }
    if (frame->opcode == COMPRESSED_SCREENSHOT) {
        return n ? error(endpoint, frame->sequence, INVALID) :
               screenshot(endpoint, frame->sequence, true);
    }
    if (frame->opcode == MEMORY) {
        if (n) {
            return error(endpoint, frame->sequence, INVALID);
        }
        if (!endpoint->memory_diagnostics) {
            return error(endpoint, frame->sequence, NOT_READY);
        }
        endpoint->memory_diagnostics(endpoint->context);
        uint8_t ack = 0;
        return send_frame(endpoint, ACK, frame->sequence, &ack, 1);
    }
    if (frame->opcode == TOUCH) {
        if (n != 5 || p[0] > 2 ||
            ((unsigned)p[1] | (unsigned)p[2] << 8) >= endpoint->input_width ||
            ((unsigned)p[3] | (unsigned)p[4] << 8) >= endpoint->input_height) {
            return error(endpoint, frame->sequence, INVALID);
        }
    } else if (frame->opcode == MOUSE) {
        if (n != 6 || p[0] > 2 || p[1] > 1 ||
            ((unsigned)p[2] | (unsigned)p[3] << 8) >= endpoint->input_width ||
            ((unsigned)p[4] | (unsigned)p[5] << 8) >= endpoint->input_height) {
            return error(endpoint, frame->sequence, INVALID);
        }
    } else if (frame->opcode == KEY) {
        if (n != 3 || p[0] > 1 || (p[1] == 0 && p[2] == 0) ||
            ((unsigned)p[1] | (unsigned)p[2] << 8) >= 357) {
            return error(endpoint, frame->sequence, INVALID);
        }
    } else if (frame->opcode == TEXT) {
        if (!n || n > 256 || !valid_utf8(p, n)) {
            return error(endpoint, frame->sequence, INVALID);
        }
    } else {
        return error(endpoint, frame->sequence, UNSUPPORTED);
    }
    if (!endpoint->input || !endpoint->input(endpoint->context, frame->opcode, p, n)) {
        return error(endpoint, frame->sequence, NOT_READY);
    }
    uint8_t ack = 0;
    return send_frame(endpoint, ACK, frame->sequence, &ack, 1);
}
