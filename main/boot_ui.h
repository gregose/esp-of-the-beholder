// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

/* Boot splash and game selector drawing (#71). Screens are composed into a
 * 320x200 RGB565 canvas in game coordinates; the board scales and places it
 * like a game frame. Layout constants follow docs/boot-ux.md. Pure C so host
 * tests exercise the production code. */

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "boot_assets.h"

enum {
    BOOT_UI_W = 320,
    BOOT_UI_H = 200,
    BOOT_UI_SLOTS = 2,
    BOOT_UI_TILE_W = 120,
    BOOT_UI_TILE_H = 150,
    BOOT_UI_TILE_Y = 31,
    BOOT_UI_FRAME = 3,
    BOOT_UI_CAPTION_Y = 189,
    BOOT_UI_INFO_LINES = 3,
    BOOT_UI_INFO_Y = 166,
    BOOT_UI_INFO_STEP = 11,
    BOOT_UI_LINE_MAX = 64, /* characters that fit in 320 px */
};

/* Fixed firmware colours (RGB565) from the asset spec. */
#define BOOT_UI_TEXT 0xF716u        /* #F0E0B0 */
#define BOOT_UI_SHADOW 0x0000u
#define BOOT_UI_FRAME_COLOR 0xE588u /* #E0B040 */
#define BOOT_UI_DIM 0xA490u         /* #A09080 */
#define BOOT_UI_STONE 0x4209u       /* #404048, missing tile art */

typedef struct {
    int x, y, w, h;
} boot_ui_rect_t;

typedef struct {
    const char *title;
    const boot_image_t *tile; /* NULL draws a plain stone tile with the title */
    bool available;
} boot_ui_entry_t;

#ifdef __cplusplus
extern "C" {
#endif

/* Greyscale at about 45% brightness, for unavailable games. */
uint16_t boot_ui_grey(uint16_t color);

int boot_ui_text_width(const char *text);
/* Draw 5x8 text with its top-left at (x, y), clipped to the canvas. */
void boot_ui_draw_text(uint16_t *canvas, const char *text, int x, int y, uint16_t color,
                       bool shadow);
void boot_ui_draw_image(uint16_t *canvas, const boot_image_t *image, int x, int y, bool grey);

/* Format the splash build-info lines. `app_date` is the "Mmm dd yyyy" compile
 * date from the app descriptor; it is shown as YYYY-MM-DD when it parses. */
void boot_ui_build_info(char lines[BOOT_UI_INFO_LINES][BOOT_UI_LINE_MAX + 1], const char *board,
                        const char *revision, bool vendor_dirty, const char *app_date,
                        const char *idf_version, const char *scummvm_version);

/* Splash lines while the chosen game loads: a loading cue for `title` and the
 * ScummVM credit, in the build-info band. */
void boot_ui_loading_info(char lines[BOOT_UI_INFO_LINES][BOOT_UI_LINE_MAX + 1], const char *title,
                          const char *scummvm_version);

void boot_ui_render_splash(uint16_t *canvas, const boot_image_t *splash,
                           const char lines[BOOT_UI_INFO_LINES][BOOT_UI_LINE_MAX + 1]);

/* Tile rectangle of slot `index` when `count` games are shown (1 or 2). */
boot_ui_rect_t boot_ui_slot_rect(size_t index, size_t count);

void boot_ui_render_selector(uint16_t *canvas, const boot_image_t *background,
                             const boot_ui_entry_t *entries, size_t count, int selected);

/* Slot under a point in canvas coordinates (tile, frame or caption), or -1. */
int boot_ui_hit_test(int x, int y, size_t count);

#ifdef __cplusplus
}
#endif
