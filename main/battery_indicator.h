// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include "battery_status.h"
#include "display_present.h"

typedef struct {
    panel_rect_t rect;
    battery_level_t level;
    bool valid;
} battery_indicator_buffer_t;

/* Only returns a rectangle when the entire 48x28 indicator fits in the right
 * black border. Never overwrites the source or reserves space by scaling it. */
panel_rect_t battery_indicator_placement(int width, int height, panel_rect_t source);

/* Runs after display_present_compose. Geometry changes are already cleared by
 * that compositor. Tracks each buffer separately, including overwritten icons
 * after invalidation. With `show` false, an icon still in this buffer is
 * cleared to the black border. Returns the rectangle needing rotation, or an
 * empty one. */
panel_rect_t battery_indicator_compose(battery_indicator_buffer_t *record,
                                       uint16_t *pixels, int width, int height,
                                       panel_rect_t source, battery_level_t level, bool show,
                                       const panel_rect_t *written, size_t count);
