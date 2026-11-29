// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

/* Boot artwork and font, generated at build time by tools/boot_assets.py from
 * the PNGs in assets/boot (#71; spec in docs/boot-ux.md). */

#include <stddef.h>
#include <stdint.h>

enum { BOOT_FONT_FIRST = 32, BOOT_FONT_LAST = 126, BOOT_FONT_W = 5, BOOT_FONT_H = 8 };

typedef struct {
    int width, height;
    int colors;
    const uint16_t *palette; /* RGB565 */
    const uint8_t *pixels;   /* width * height palette indices, row-major */
} boot_image_t;

typedef struct {
    const char *game_id;
    const boot_image_t *image;
} boot_tile_t;

#ifdef __cplusplus
extern "C" {
#endif

/* Rows top to bottom; bit 7 is the leftmost pixel. */
extern const uint8_t boot_font_glyphs[BOOT_FONT_LAST - BOOT_FONT_FIRST + 1][BOOT_FONT_H];
extern const boot_image_t boot_image_splash;
extern const boot_image_t boot_image_selector;
extern const boot_tile_t boot_tiles[];
extern const size_t boot_tile_count;

#ifdef __cplusplus
}
#endif
