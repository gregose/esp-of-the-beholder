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
    BOOT_UI_BANNER_H = 14, /* "Not found on SD card" band across a missing tile */
    BOOT_UI_HOLD_MS = 600, /* press this long to start a game normally */
};

/* Fixed firmware colours (RGB565) from the asset spec. */
#define BOOT_UI_TEXT 0xF716u        /* #F0E0B0 */
#define BOOT_UI_SHADOW 0x0000u
#define BOOT_UI_FRAME_COLOR 0xE588u /* #E0B040 */
#define BOOT_UI_DIM 0xA490u         /* #A09080 */
#define BOOT_UI_STONE 0x4209u       /* #404048, missing tile art */
#define BOOT_UI_FRAME_TRACK 0x72C4u /* #705820, unfilled part of a hold frame */
#define BOOT_UI_BANNER 0x0000u      /* missing-game banner */

/* Generic selector tips for the caption band. */
#define BOOT_UI_TIP_CONTINUE "Tap to continue last save. Hold to start from title."
#define BOOT_UI_TIP_START "Tap to start"

typedef struct {
    int x, y, w, h;
} boot_ui_rect_t;

typedef struct {
    const char *title;
    const boot_image_t *tile; /* NULL draws a plain stone tile with the title */
    bool available;
} boot_ui_entry_t;

/* Tap/hold tracking for one selector press. Zero-initialize. */
typedef struct {
    int slot; /* pressed slot while active */
    uint32_t start_ms;
    bool active;
} boot_ui_press_t;

typedef enum {
    BOOT_UI_PRESS_NONE = 0,
    BOOT_UI_PRESS_TAP,  /* released on the same available tile before the hold time */
    BOOT_UI_PRESS_HOLD, /* held on the same available tile for BOOT_UI_HOLD_MS */
} boot_ui_press_result_t;

#ifdef __cplusplus
extern "C" {
#endif

/* A press starts only on an available tile (slot >= 0). */
void boot_ui_press_down(boot_ui_press_t *press, int slot, bool available, uint32_t now_ms);
/* Moving off the pressed tile cancels the press. */
void boot_ui_press_move(boot_ui_press_t *press, int slot);
boot_ui_press_result_t boot_ui_press_up(boot_ui_press_t *press, int slot, uint32_t now_ms);
/* Completes a hold once BOOT_UI_HOLD_MS has passed; *permille (optional) is
 * the hold progress 0..1000, 0 without an active press. */
boot_ui_press_result_t boot_ui_press_tick(boot_ui_press_t *press, uint32_t now_ms, int *permille);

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

/* Splash lines for a launch notice: two message lines and the credit. */
void boot_ui_notice_info(char lines[BOOT_UI_INFO_LINES][BOOT_UI_LINE_MAX + 1], const char *line1,
                         const char *line2, const char *scummvm_version);

void boot_ui_render_splash(uint16_t *canvas, const boot_image_t *splash,
                           const char lines[BOOT_UI_INFO_LINES][BOOT_UI_LINE_MAX + 1]);

/* Tile rectangle of slot `index` when `count` games are shown (1 or 2). */
boot_ui_rect_t boot_ui_slot_rect(size_t index, size_t count);

/* `hold_permille` (0..1000) fills the selected tile's frame clockwise from its
 * top-left corner; 0 draws the plain selection frame. `tip` (may be NULL) is
 * centred in the caption band when any game is available. Missing games are
 * greyed with a "Not found on SD card" banner across the tile. */
void boot_ui_render_selector(uint16_t *canvas, const boot_image_t *background,
                             const boot_ui_entry_t *entries, size_t count, int selected,
                             int hold_permille, const char *tip);

/* Slot under a point in canvas coordinates (tile or its frame), or -1. */
int boot_ui_hit_test(int x, int y, size_t count);

#ifdef __cplusplus
}
#endif
