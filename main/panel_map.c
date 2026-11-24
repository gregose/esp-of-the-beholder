// SPDX-License-Identifier: GPL-3.0-or-later
#include "panel_map.h"

#include <stdint.h>

panel_rect_t panel_fit_rect(int panel_w, int panel_h, int game_w, int game_h)
{
    panel_rect_t r = {0, 0, panel_w, panel_h};
    if (panel_w <= 0 || panel_h <= 0 || game_w <= 0 || game_h <= 0) return r;
    r.h = (int)((int64_t)panel_w * game_h / game_w);
    if (r.h > panel_h) {
        r.h = panel_h;
        r.w = (int)((int64_t)panel_h * game_w / game_h);
    }
    r.x = (panel_w - r.w) / 2;
    r.y = (panel_h - r.h) / 2;
    return r;
}

static int clamp(int v, int lo, int hi)
{
    return v < lo ? lo : v > hi ? hi : v;
}

bool panel_map_point(const panel_rect_t *dst, int panel_w, int panel_h,
                     int game_w, int game_h, int panel_x, int panel_y,
                     int *game_x, int *game_y)
{
    if (!dst || dst->w <= 0 || dst->h <= 0 || game_w <= 0 || game_h <= 0 ||
        panel_x < 0 || panel_y < 0 || panel_x >= panel_w || panel_y >= panel_h) {
        return false;
    }
    int x = clamp(panel_x, dst->x, dst->x + dst->w - 1) - dst->x;
    int y = clamp(panel_y, dst->y, dst->y + dst->h - 1) - dst->y;
    *game_x = clamp((int)((int64_t)x * game_w / dst->w), 0, game_w - 1);
    *game_y = clamp((int)((int64_t)y * game_h / dst->h), 0, game_h - 1);
    return true;
}
