// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

/* Board-agnostic rotation between a logical presentation surface and a
 * physical panel whose native scan order differs (for example a portrait-native
 * panel presenting landscape). Pure C so host tests can check it exactly. */

#include <stdbool.h>
#include <stdint.h>

#include "panel_map.h"

#ifdef __cplusplus
extern "C" {
#endif

/* Clockwise rotation applied to logical content to reach panel memory. */
typedef enum {
    PANEL_ROTATE_0 = 0,
    PANEL_ROTATE_90 = 1,
    PANEL_ROTATE_180 = 2,
    PANEL_ROTATE_270 = 3,
} panel_rotation_t;

/* Physical size of a logical_w x logical_h surface under `rotation`. */
void panel_rotate_size(panel_rotation_t rotation, int logical_w, int logical_h,
                       int *physical_w, int *physical_h);

/* Map a logical point to its physical pixel; false when out of range. */
bool panel_rotate_point(panel_rotation_t rotation, int logical_w, int logical_h,
                        int x, int y, int *physical_x, int *physical_y);

/* Map a physical pixel back to logical coordinates; false when out of range. */
bool panel_unrotate_point(panel_rotation_t rotation, int logical_w, int logical_h,
                          int physical_x, int physical_y, int *x, int *y);

/* Physical rectangle covering a logical rectangle (clipped to the surface). */
panel_rect_t panel_rotate_rect(panel_rotation_t rotation, int logical_w, int logical_h,
                               panel_rect_t logical);

/* Copy logical RGB565 rectangle `r` from `src` (stride logical_w) into the
 * rotated physical buffer `dst` (stride = physical width). */
void panel_rotate_copy(panel_rotation_t rotation, int logical_w, int logical_h,
                       const uint16_t *src, uint16_t *dst, panel_rect_t r);

#ifdef __cplusplus
}
#endif
