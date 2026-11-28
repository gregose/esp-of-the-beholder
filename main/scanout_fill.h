// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

/* Board-agnostic composition of a game or overlay surface into RGB565 panel
 * rows. The lookup tables reproduce the forward nearest-neighbour blit,
 * letterbox clearing and software cursor that EspGraphicsManager used to draw
 * directly. Pure C so host tests exercise the production code. */

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "panel_map.h"

#ifdef __cplusplus
extern "C" {
#endif

enum { SCANOUT_MAX_PANEL_W = 1280, SCANOUT_MAX_PANEL_H = 1280 };

typedef enum {
    SCANOUT_BLANK = 0,
    SCANOUT_CLUT8 = 1,  /* 8-bit indices through `palette` */
    SCANOUT_RGB565 = 2, /* 16-bit pixels used as-is */
} scanout_format_t;

/* What the backend reports; it knows nothing about the panel. */
typedef struct {
    scanout_format_t format;
    const uint8_t *pixels;     /* source rows; NULL means blank */
    int pitch;                 /* bytes per source row */
    int width, height;         /* source size */
    const uint16_t *palette;   /* 256 RGB565 entries, CLUT8 only */
    /* Optional CLUT8 software cursor in source coordinates (top-left corner).
     * Indices equal to cursor_key are transparent. NULL means none. */
    const uint8_t *cursor;
    int cursor_x, cursor_y, cursor_w, cursor_h;
    uint32_t cursor_key;
    const uint16_t *cursor_palette; /* 256 RGB565 entries */
} scanout_source_t;

typedef struct {
    scanout_source_t src;
    panel_rect_t dst;          /* placement on the panel, chosen by the board */
    /* Derived by scanout_prepare(): panel row/column -> source row/column,
     * -1 outside `dst`. Matches the forward nearest-neighbour blit. */
    int panel_w, panel_h;
    int16_t row_src[SCANOUT_MAX_PANEL_H];
    int16_t col_src[SCANOUT_MAX_PANEL_W];
    /* When every source column maps to its own non-empty panel run (upscale),
     * column i covers [col_start[i], col_start[i + 1]) and rows convert one
     * source pixel per run. */
    bool col_runs;
    int16_t col_start[SCANOUT_MAX_PANEL_W + 1];
} scanout_frame_t;

/* Validate the source and build the lookup tables for a panel. */
bool scanout_prepare(scanout_frame_t *frame, const scanout_source_t *src, panel_rect_t dst,
                     int panel_w, int panel_h);

/* Fill `count_px` RGB565 pixels starting at panel pixel `pos_px`. Both must be
 * whole panel rows. A NULL frame fills black. Returns the number of rows that
 * were converted from the source rather than copied from the previous row. */
int scanout_fill(const scanout_frame_t *frame, uint16_t *out, int pos_px, int count_px,
                 int panel_w);

/* Fill a clipped panel rectangle into the full framebuffer, preserving pixels
 * outside it. Returns converted row spans, like scanout_fill(). */
int scanout_fill_rect(const scanout_frame_t *frame, uint16_t *fb, panel_rect_t rect);

#ifdef __cplusplus
}
#endif
