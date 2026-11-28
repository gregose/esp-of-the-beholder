// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

/* Board-agnostic present contract.
 *
 * The graphics backend describes its current surface (game or overlay) as a
 * scanout_source_t plus the damage rectangles, in source coordinates, that
 * changed since its previous present. It knows nothing about panel size or
 * placement. A board layer chooses the placement (scale/letterbox), owns the
 * panel buffers and uses display_present_compose() to bring one of its RGB565
 * buffers up to date before pushing it to the panel. */

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "panel_map.h"
#include "scanout_fill.h"

#ifdef __cplusplus
extern "C" {
#endif

/* Rectangle in source (game or overlay) coordinates. */
typedef struct {
    int x, y, w, h;
} display_rect_t;

/* Cheap, always-on counters for one logging window. */
typedef struct {
    uint32_t frames;          /* composed frames */
    uint32_t full_redraws;    /* frames that rewrote the whole panel */
    uint64_t pixels_written;  /* panel pixels written (converted, copied or cleared) */
    uint64_t rows_written;    /* panel rows touched */
    uint64_t rows_converted;  /* source rows converted (others were row copies) */
    uint64_t damage_pixels;   /* source pixels reported as damaged */
    uint64_t compose_us;      /* board-measured CPU time spent composing */
    uint32_t max_compose_us;
    uint64_t present_us;      /* board-measured compose + push + swap wait */
    uint32_t max_present_us;
} display_present_stats_t;

enum { DISPLAY_PRESENT_BUFFERS = 2, DISPLAY_PRESENT_RECTS = 8 };

typedef struct {
    uint16_t *pixels;
    bool valid;
    size_t count;
    panel_rect_t stale[DISPLAY_PRESENT_RECTS];
} display_buffer_t;

typedef struct {
    int panel_w, panel_h;
    scanout_frame_t frame;
    display_present_stats_t stats;
    display_buffer_t buffers[DISPLAY_PRESENT_BUFFERS];
    bool have_source;
    scanout_source_t previous;
    panel_rect_t previous_dst;
    uint16_t palette[256], cursor_palette[256];
    /* Panel rectangles the last successful compose wrote, for boards that
     * copy or transform the composed buffer further (e.g. rotation). */
    panel_rect_t written[DISPLAY_PRESENT_RECTS];
    size_t written_count;
} display_present_t;

bool display_present_init(display_present_t *dp, int panel_w, int panel_h);

/* Bring panel buffer `buffer` (`fb`, panel_w * panel_h RGB565 pixels, row
 * stride panel_w) up to date with `src` placed at `dst`. `damage` lists the
 * source regions changed since the previous compose (including in-place cursor
 * shape edits). Buffer IDs are stable, in [0, DISPLAY_PRESENT_BUFFERS).
 * Palette contents and cursor placement/visibility are also compared. Stale
 * damage accumulates for every buffer, even when it is not selected.
 * Returns false on invalid input; `fb` is then left untouched. */
bool display_present_compose(display_present_t *dp, unsigned buffer, uint16_t *fb,
                             const scanout_source_t *src, panel_rect_t dst,
                             const display_rect_t *damage, size_t damage_count);

/* The board's buffers were changed or lost outside display_present_compose()
 * (for example a failed or uncertain push); the next composes redraw fully. */
void display_present_invalidate(display_present_t *dp);

/* Add one board-measured frame's compose and total present durations. */
void display_present_record_time(display_present_t *dp, uint32_t compose_us, uint32_t present_us);

/* Return the current window's counters and start a new window. */
display_present_stats_t display_present_take_stats(display_present_t *dp);

#ifdef __cplusplus
}
#endif
