// SPDX-License-Identifier: GPL-3.0-or-later
#include "battery_indicator.h"

enum { ICON_W = 48, ICON_H = 28, CELL = 3 };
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

static void cell(uint16_t *pixels, int stride, panel_rect_t r, int x, int y,
                 uint16_t color)
{
    for (int yy = 0; yy < CELL; ++yy) {
        for (int xx = 0; xx < CELL; ++xx) {
            pixels[(r.y + y * CELL + yy) * stride + r.x + x * CELL + xx] = color;
        }
    }
}

panel_rect_t battery_indicator_compose(battery_indicator_buffer_t *record,
                                       uint16_t *pixels, int width, int height,
                                       panel_rect_t source, battery_level_t level,
                                       const panel_rect_t *written, size_t count)
{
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
    for (int x = 0; x < 14; ++x) {
        cell(pixels, width, r, x, 0, OUTLINE);
        cell(pixels, width, r, x, 6, OUTLINE);
    }
    for (int y = 1; y < 6; ++y) {
        cell(pixels, width, r, 0, y, OUTLINE);
        cell(pixels, width, r, 13, y, OUTLINE);
    }
    for (int y = 2; y < 5; ++y) cell(pixels, width, r, 14, y, OUTLINE);
    if (level >= BATTERY_ONE_BAR && level <= BATTERY_FOUR_BARS) {
        const int bars = level - BATTERY_ONE_BAR + 1;
        for (int b = 0; b < bars; ++b) {
            for (int y = 2; y < 5; ++y) {
                cell(pixels, width, r, 2 + b * 3, y, FILL);
                cell(pixels, width, r, 3 + b * 3, y, FILL);
            }
        }
    } else if (level == BATTERY_LOW) {
        cell(pixels, width, r, 2, 4, FILL);
        cell(pixels, width, r, 3, 4, FILL);
    } else if (level == BATTERY_CRITICAL) {
        cell(pixels, width, r, 6, 1, OUTLINE);
        cell(pixels, width, r, 6, 2, OUTLINE);
        cell(pixels, width, r, 6, 4, OUTLINE);
    } else {
        static const unsigned question[] = {0x7, 0x4, 0x2, 0x0, 0x2};
        for (int y = 0; y < 5; ++y) {
            for (int x = 0; x < 3; ++x) {
                if (question[y] & (1u << x)) cell(pixels, width, r, 5 + x, 1 + y, OUTLINE);
            }
        }
    }
    *record = (battery_indicator_buffer_t){.rect = r, .level = level, .valid = true};
    return r;
}
