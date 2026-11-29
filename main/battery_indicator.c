// SPDX-License-Identifier: GPL-3.0-or-later
#include "battery_indicator.h"

enum { ICON_W = 48, ICON_H = 28 };
/* RGB565: dim pewter (#707878), muted sage (#788878). No palette dependency. */
enum { OUTLINE = 0x73cf, FILL = 0x7c4f };

panel_rect_t battery_indicator_placement(int width, int height, panel_rect_t source)
{
    const int right = source.x + source.w;
    if (source.w <= 0 || source.h <= 0 || source.x < 0 || right > width ||
        width - right < ICON_W + 8 || height < ICON_H + 32) {
        return (panel_rect_t){0};
    }
    return (panel_rect_t){right + (width - right - ICON_W) / 2, 16, ICON_W, ICON_H};
}

static bool intersects(panel_rect_t a, panel_rect_t b)
{
    return a.x < b.x + b.w && b.x < a.x + a.w &&
           a.y < b.y + b.h && b.y < a.y + a.h;
}

static void fill(uint16_t *pixels, int stride, panel_rect_t r, int x, int y,
                 int w, int h, uint16_t color)
{
    for (int yy = 0; yy < h; ++yy) {
        for (int xx = 0; xx < w; ++xx) {
            pixels[(r.y + y + yy) * stride + r.x + x + xx] = color;
        }
    }
}

/* 2-pixel-stroke question mark, 6x9 at (18,6); bit 0 is the leftmost pixel. */
static const uint8_t QUESTION[9] = {0x1e, 0x33, 0x30, 0x18, 0x0c, 0x0c, 0x00, 0x0c, 0x0c};

panel_rect_t battery_indicator_compose(battery_indicator_buffer_t *record,
                                       uint16_t *pixels, int width, int height,
                                       panel_rect_t source, battery_level_t level, bool show,
                                       const panel_rect_t *written, size_t count)
{
    if (!show) {
        const panel_rect_t old = record->rect;
        const bool stale = record->valid && !intersects(old, source);
        record->valid = false;
        if (!stale) return (panel_rect_t){0};
        for (int y = 0; y < old.h; ++y) {
            for (int x = 0; x < old.w; ++x) pixels[(old.y + y) * width + old.x + x] = 0;
        }
        return old;
    }
    const panel_rect_t r = battery_indicator_placement(width, height, source);
    if (!r.w) {
        record->valid = false;
        return r;
    }
    bool repaint = !record->valid || record->level != level ||
                   record->rect.x != r.x || record->rect.y != r.y;
    for (size_t i = 0; i < count; ++i) {
        if (intersects(r, written[i])) repaint = true;
    }
    if (!repaint) return (panel_rect_t){0};
    for (int y = 0; y < r.h; ++y) {
        for (int x = 0; x < r.w; ++x) pixels[(r.y + y) * width + r.x + x] = 0;
    }
    /* 3-pixel outline: body 42x21 plus a 3x9 terminal. Interior x3..38, y3..17.
     * Every interior mark keeps at least two clear pixels from the outline. */
    fill(pixels, width, r, 0, 0, 42, 3, OUTLINE);
    fill(pixels, width, r, 0, 18, 42, 3, OUTLINE);
    fill(pixels, width, r, 0, 3, 3, 15, OUTLINE);
    fill(pixels, width, r, 39, 3, 3, 15, OUTLINE);
    fill(pixels, width, r, 42, 6, 3, 9, OUTLINE);
    if (level >= BATTERY_ONE_BAR && level <= BATTERY_FOUR_BARS) {
        const int bars = level - BATTERY_ONE_BAR + 1;
        for (int b = 0; b < bars; ++b) fill(pixels, width, r, 6 + b * 8, 6, 6, 9, FILL);
    } else if (level == BATTERY_LOW) {
        fill(pixels, width, r, 6, 12, 6, 3, FILL);
    } else if (level == BATTERY_CRITICAL) {
        fill(pixels, width, r, 20, 6, 2, 6, OUTLINE);
        fill(pixels, width, r, 20, 13, 2, 2, OUTLINE);
    } else {
        for (int y = 0; y < 9; ++y) {
            for (int x = 0; x < 6; ++x) {
                if (QUESTION[y] & (1u << x)) fill(pixels, width, r, 18 + x, 6 + y, 1, 1, OUTLINE);
            }
        }
    }
    *record = (battery_indicator_buffer_t){.rect = r, .level = level, .valid = true};
    return r;
}
