// SPDX-License-Identifier: GPL-3.0-or-later
#include "display_present.h"

#include <string.h>

bool display_present_init(display_present_t *dp, int panel_w, int panel_h)
{
    if (!dp || panel_w <= 0 || panel_h <= 0 ||
        panel_w > SCANOUT_MAX_PANEL_W || panel_h > SCANOUT_MAX_PANEL_H) {
        return false;
    }
    memset(dp, 0, sizeof(*dp));
    dp->panel_w = panel_w;
    dp->panel_h = panel_h;
    return true;
}

static uint64_t damage_area(const scanout_source_t *src, const display_rect_t *damage,
                            size_t count)
{
    uint64_t area = 0;
    for (size_t i = 0; i < count; ++i) {
        int x0 = damage[i].x, y0 = damage[i].y;
        int x1 = x0 + damage[i].w, y1 = y0 + damage[i].h;
        if (x0 < 0) x0 = 0;
        if (y0 < 0) y0 = 0;
        if (x1 > src->width) x1 = src->width;
        if (y1 > src->height) y1 = src->height;
        if (x1 > x0 && y1 > y0) {
            area += (uint64_t)(x1 - x0) * (uint64_t)(y1 - y0);
        }
    }
    return area;
}

bool display_present_compose(display_present_t *dp, unsigned buffer, uint16_t *fb,
                             const scanout_source_t *src, panel_rect_t dst,
                             const display_rect_t *damage, size_t damage_count)
{
    (void)buffer;
    if (!dp || !fb || !src ||
        !scanout_prepare(&dp->frame, src, dst, dp->panel_w, dp->panel_h)) {
        return false;
    }
    const int pw = dp->panel_w, ph = dp->panel_h;
    /* Panel buffers alternate, so the target may hold an older frame: rebuild
     * the whole panel, including letterbox bands. */
    const int converted = scanout_fill(&dp->frame, fb, 0, pw * ph, pw);
    display_present_stats_t *s = &dp->stats;
    ++s->frames;
    ++s->full_redraws;
    s->pixels_written += (uint64_t)pw * (uint64_t)ph;
    s->rows_written += (uint64_t)ph;
    s->rows_converted += (uint64_t)converted;
    s->damage_pixels += damage ? damage_area(src, damage, damage_count) : 0;
    return true;
}

void display_present_invalidate(display_present_t *dp)
{
    (void)dp;
}

void display_present_record_time(display_present_t *dp, uint32_t compose_us, uint32_t present_us)
{
    if (!dp) {
        return;
    }
    display_present_stats_t *s = &dp->stats;
    s->compose_us += compose_us;
    if (compose_us > s->max_compose_us) {
        s->max_compose_us = compose_us;
    }
    s->present_us += present_us;
    if (present_us > s->max_present_us) {
        s->max_present_us = present_us;
    }
}

display_present_stats_t display_present_take_stats(display_present_t *dp)
{
    display_present_stats_t s = dp->stats;
    memset(&dp->stats, 0, sizeof(dp->stats));
    return s;
}
