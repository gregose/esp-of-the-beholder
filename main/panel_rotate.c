// SPDX-License-Identifier: GPL-3.0-or-later
#include "panel_rotate.h"

#include <string.h>

enum { TILE = 32 };

void panel_rotate_size(panel_rotation_t rotation, int logical_w, int logical_h,
                       int *physical_w, int *physical_h)
{
    bool swap = rotation == PANEL_ROTATE_90 || rotation == PANEL_ROTATE_270;
    *physical_w = swap ? logical_h : logical_w;
    *physical_h = swap ? logical_w : logical_h;
}

bool panel_rotate_point(panel_rotation_t rotation, int logical_w, int logical_h,
                        int x, int y, int *physical_x, int *physical_y)
{
    if (x < 0 || y < 0 || x >= logical_w || y >= logical_h) return false;
    switch (rotation) {
    case PANEL_ROTATE_90:  *physical_x = logical_h - 1 - y; *physical_y = x; break;
    case PANEL_ROTATE_180: *physical_x = logical_w - 1 - x; *physical_y = logical_h - 1 - y; break;
    case PANEL_ROTATE_270: *physical_x = y; *physical_y = logical_w - 1 - x; break;
    default:               *physical_x = x; *physical_y = y; break;
    }
    return true;
}

bool panel_unrotate_point(panel_rotation_t rotation, int logical_w, int logical_h,
                          int physical_x, int physical_y, int *x, int *y)
{
    int pw, ph;
    panel_rotate_size(rotation, logical_w, logical_h, &pw, &ph);
    if (physical_x < 0 || physical_y < 0 || physical_x >= pw || physical_y >= ph) return false;
    switch (rotation) {
    case PANEL_ROTATE_90:  *x = physical_y; *y = logical_h - 1 - physical_x; break;
    case PANEL_ROTATE_180: *x = logical_w - 1 - physical_x; *y = logical_h - 1 - physical_y; break;
    case PANEL_ROTATE_270: *x = logical_w - 1 - physical_y; *y = physical_x; break;
    default:               *x = physical_x; *y = physical_y; break;
    }
    return true;
}

static panel_rect_t clip(int logical_w, int logical_h, panel_rect_t r)
{
    int x0 = r.x < 0 ? 0 : r.x, y0 = r.y < 0 ? 0 : r.y;
    int x1 = r.x + r.w > logical_w ? logical_w : r.x + r.w;
    int y1 = r.y + r.h > logical_h ? logical_h : r.y + r.h;
    if (r.w <= 0 || r.h <= 0 || x1 <= x0 || y1 <= y0) return (panel_rect_t){0};
    return (panel_rect_t){x0, y0, x1 - x0, y1 - y0};
}

panel_rect_t panel_rotate_rect(panel_rotation_t rotation, int logical_w, int logical_h,
                               panel_rect_t logical)
{
    panel_rect_t r = clip(logical_w, logical_h, logical);
    if (!r.w) return r;
    switch (rotation) {
    case PANEL_ROTATE_90:  return (panel_rect_t){logical_h - r.y - r.h, r.x, r.h, r.w};
    case PANEL_ROTATE_180: return (panel_rect_t){logical_w - r.x - r.w, logical_h - r.y - r.h, r.w, r.h};
    case PANEL_ROTATE_270: return (panel_rect_t){r.y, logical_w - r.x - r.w, r.h, r.w};
    default:               return r;
    }
}

void panel_rotate_copy(panel_rotation_t rotation, int logical_w, int logical_h,
                       const uint16_t *src, uint16_t *dst, panel_rect_t rect)
{
    panel_rect_t r = clip(logical_w, logical_h, rect);
    if (!r.w) return;
    int pw, ph;
    panel_rotate_size(rotation, logical_w, logical_h, &pw, &ph);
    (void)ph;
    if (rotation == PANEL_ROTATE_0) {
        for (int y = r.y; y < r.y + r.h; ++y) {
            memcpy(dst + (size_t)y * pw + r.x, src + (size_t)y * logical_w + r.x,
                   (size_t)r.w * sizeof(*dst));
        }
        return;
    }
    if (rotation == PANEL_ROTATE_180) {
        for (int y = r.y; y < r.y + r.h; ++y) {
            const uint16_t *s = src + (size_t)y * logical_w + r.x;
            uint16_t *d = dst + (size_t)(logical_h - 1 - y) * pw + (logical_w - 1 - r.x);
            for (int x = 0; x < r.w; ++x) *d-- = *s++;
        }
        return;
    }
    /* 90/270: walk tiles so source reads and panel writes both stay local. */
    for (int ty = r.y; ty < r.y + r.h; ty += TILE) {
        int ty1 = ty + TILE < r.y + r.h ? ty + TILE : r.y + r.h;
        for (int tx = r.x; tx < r.x + r.w; tx += TILE) {
            int tx1 = tx + TILE < r.x + r.w ? tx + TILE : r.x + r.w;
            for (int x = tx; x < tx1; ++x) {
                const uint16_t *s = src + (size_t)ty * logical_w + x;
                if (rotation == PANEL_ROTATE_90) {
                    uint16_t *d = dst + (size_t)x * pw + (logical_h - 1 - ty);
                    for (int y = ty; y < ty1; ++y, s += logical_w) *d-- = *s;
                } else {
                    uint16_t *d = dst + (size_t)(logical_w - 1 - x) * pw + ty;
                    for (int y = ty; y < ty1; ++y, s += logical_w) *d++ = *s;
                }
            }
        }
    }
}
