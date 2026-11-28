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
        int64_t x1 = (int64_t)x0 + damage[i].w, y1 = (int64_t)y0 + damage[i].h;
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

static panel_rect_t unite(panel_rect_t a, panel_rect_t b)
{
    int x = a.x < b.x ? a.x : b.x, y = a.y < b.y ? a.y : b.y;
    int right = a.x + a.w > b.x + b.w ? a.x + a.w : b.x + b.w;
    int bottom = a.y + a.h > b.y + b.h ? a.y + a.h : b.y + b.h;
    return (panel_rect_t){x, y, right - x, bottom - y};
}

static void add_rect(display_buffer_t *b, panel_rect_t r)
{
    if (r.w <= 0 || r.h <= 0 || !b->valid) return;
    for (size_t i = 0; i < b->count;) {
        panel_rect_t a = b->stale[i];
        if (r.x <= a.x + a.w && a.x <= r.x + r.w &&
            r.y <= a.y + a.h && a.y <= r.y + r.h) {
            r = unite(r, a);
            b->stale[i] = b->stale[--b->count];
            i = 0;
        } else {
            ++i;
        }
    }
    if (b->count == DISPLAY_PRESENT_RECTS) {
        for (size_t i = 0; i < b->count; ++i) r = unite(r, b->stale[i]);
        b->count = 0;
    }
    b->stale[b->count++] = r;
}

/* Forward bounds, not inverse lookup: downscaled cursor pixels can cover a
 * panel pixel whose final source index belongs to a later overlapping run. */
static panel_rect_t map_damage(const display_present_t *dp, display_rect_t r)
{
    const scanout_source_t *s = &dp->frame.src;
    panel_rect_t d = dp->frame.dst;
    int x = r.x < 0 ? 0 : r.x, y = r.y < 0 ? 0 : r.y;
    int64_t right = (int64_t)r.x + r.w, bottom = (int64_t)r.y + r.h;
    if (right > s->width) right = s->width;
    if (bottom > s->height) bottom = s->height;
    if (s->format == SCANOUT_BLANK || right <= x || bottom <= y) return (panel_rect_t){0};
    int64_t x0 = d.x + (int64_t)x * d.w / s->width;
    int64_t y0 = d.y + (int64_t)y * d.h / s->height;
    int64_t x1 = d.x + right * d.w / s->width;
    int64_t y1 = d.y + bottom * d.h / s->height;
    int64_t last_x = d.x + (right - 1) * d.w / s->width + 1;
    int64_t last_y = d.y + (bottom - 1) * d.h / s->height + 1;
    if (x1 < last_x) x1 = last_x;
    if (y1 < last_y) y1 = last_y;
    if (x0 < 0) x0 = 0;
    if (y0 < 0) y0 = 0;
    if (x1 > dp->panel_w) x1 = dp->panel_w;
    if (y1 > dp->panel_h) y1 = dp->panel_h;
    if (x1 <= x0 || y1 <= y0) return (panel_rect_t){0};
    return (panel_rect_t){(int)x0, (int)y0, (int)(x1 - x0), (int)(y1 - y0)};
}

static void damage_all(display_present_t *dp, display_rect_t r)
{
    panel_rect_t mapped = map_damage(dp, r);
    for (unsigned b = 0; b < DISPLAY_PRESENT_BUFFERS; ++b) add_rect(&dp->buffers[b], mapped);
}

static display_rect_t cursor_rect(const scanout_source_t *s)
{
    return (display_rect_t){s->cursor_x, s->cursor_y,
                           s->cursor ? s->cursor_w : 0, s->cursor ? s->cursor_h : 0};
}

bool display_present_compose(display_present_t *dp, unsigned buffer, uint16_t *fb,
                             const scanout_source_t *src, panel_rect_t dst,
                             const display_rect_t *damage, size_t damage_count)
{
    if (!dp || !fb || !src || buffer >= DISPLAY_PRESENT_BUFFERS ||
        (damage_count && !damage) ||
        !scanout_prepare(&dp->frame, src, dst, dp->panel_w, dp->panel_h)) {
        return false;
    }
    src = &dp->frame.src;
    const int pw = dp->panel_w, ph = dp->panel_h;
    const scanout_source_t *old = &dp->previous;
    bool layout = !dp->have_source || src->format != old->format ||
        src->pixels != old->pixels || src->pitch != old->pitch ||
        src->width != old->width || src->height != old->height ||
        dst.x != dp->previous_dst.x || dst.y != dp->previous_dst.y ||
        dst.w != dp->previous_dst.w || dst.h != dp->previous_dst.h;
    if (layout) display_present_invalidate(dp);
    if (src->format == SCANOUT_CLUT8) {
        if (!dp->have_source || old->format != SCANOUT_CLUT8 ||
            memcmp(dp->palette, src->palette, sizeof(dp->palette))) {
            damage_all(dp, (display_rect_t){0, 0, src->width, src->height});
        }
        memcpy(dp->palette, src->palette, sizeof(dp->palette));
    }
    bool cursor_changed = !dp->have_source || src->cursor != old->cursor ||
        src->cursor_x != old->cursor_x || src->cursor_y != old->cursor_y ||
        src->cursor_w != old->cursor_w || src->cursor_h != old->cursor_h ||
        src->cursor_key != old->cursor_key;
    if (src->cursor) {
        cursor_changed |= memcmp(dp->cursor_palette, src->cursor_palette,
                                 sizeof(dp->cursor_palette)) != 0;
        memcpy(dp->cursor_palette, src->cursor_palette, sizeof(dp->cursor_palette));
    }
    if (cursor_changed) {
        damage_all(dp, cursor_rect(old));
        damage_all(dp, cursor_rect(src));
    }
    for (size_t i = 0; i < damage_count; ++i) damage_all(dp, damage[i]);
    dp->previous = *src;
    dp->previous_dst = dst;
    dp->have_source = true;
    display_buffer_t *b = &dp->buffers[buffer];
    if (b->pixels != fb) { b->valid = false; b->pixels = fb; }
    display_present_stats_t *s = &dp->stats;
    ++s->frames;
    dp->written_count = 0;
    if (!b->valid) {
        dp->written[dp->written_count++] = (panel_rect_t){0, 0, pw, ph};
        ++s->full_redraws;
        s->pixels_written += (uint64_t)pw * ph;
        s->rows_written += ph;
        s->rows_converted += scanout_fill(&dp->frame, fb, 0, pw * ph, pw);
    } else {
        for (size_t i = 0; i < b->count; ++i) {
            panel_rect_t r = b->stale[i];
            dp->written[dp->written_count++] = r;
            s->pixels_written += (uint64_t)r.w * r.h;
            s->rows_written += r.h;
            s->rows_converted += scanout_fill_rect(&dp->frame, fb, r);
            if (r.x == 0 && r.y == 0 && r.w == pw && r.h == ph) ++s->full_redraws;
        }
    }
    b->valid = true;
    b->count = 0;
    s->damage_pixels += damage ? damage_area(src, damage, damage_count) : 0;
    return true;
}

void display_present_invalidate(display_present_t *dp)
{
    if (!dp) return;
    for (unsigned b = 0; b < DISPLAY_PRESENT_BUFFERS; ++b) {
        dp->buffers[b].valid = false;
        dp->buffers[b].count = 0;
    }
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
