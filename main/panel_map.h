// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <stdbool.h>

/* Board-agnostic mapping between a physical panel and a game surface. All
 * values derive from the panel and game sizes; nothing is panel-specific. */
typedef struct {
    int x, y, w, h;
} panel_rect_t;

#ifdef __cplusplus
extern "C" {
#endif

/* Largest aspect-preserving rectangle for the game, centred on the panel. */
panel_rect_t panel_fit_rect(int panel_w, int panel_h, int game_w, int game_h);

/* Map a panel point to game coordinates. Points outside the panel are
 * rejected; points in letterbox borders clamp to the nearest game edge. */
bool panel_map_point(const panel_rect_t *dst, int panel_w, int panel_h,
                     int game_w, int game_h, int panel_x, int panel_y,
                     int *game_x, int *game_y);

#ifdef __cplusplus
}
#endif
