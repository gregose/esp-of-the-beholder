// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

/* Display contract every board implements. The graphics backend reports a
 * source surface and its damage; the board owns panel geometry, placement,
 * buffering and pushing. Nothing here is specific to one panel. */

#include <stddef.h>

#include "display_present.h"
#include "esp_err.h"
#include "panel_map.h"

#ifdef __cplusplus
extern "C" {
#endif

/* Logical presentation size in pixels, after any board rotation; the GUI
 * overlay, placement and injected input coordinates use this size. */
void board_display_size(int *width, int *height);

/* Where the board places a source of this size on its panel. The backend uses
 * it only to map touch points back to source coordinates. */
panel_rect_t board_display_placement(int src_width, int src_height);

/* A board-owned decoration changed since the last successful present.
 * Lets the backend present even when the game itself is idle. */
bool board_display_needs_present(void);

/* Board-owned status decorations such as the battery gauge (#71). */
typedef enum {
    BOARD_STATUS_SHOW,       /* default; includes an "unknown" reading */
    BOARD_STATUS_HIDE,
    BOARD_STATUS_WHEN_KNOWN, /* only once a genuine reading exists */
} board_status_mode_t;

/* Takes effect with the next present; board_display_needs_present() reports
 * when that would change the panel. Boards without decorations ignore it. */
void board_display_set_status_mode(board_status_mode_t mode);

/* Show `src`. `damage` lists source rectangles changed since the previous
 * successful present; a NULL or blank source shows black. On failure the
 * caller keeps its damage and reports it again with the next present. */
esp_err_t board_display_present(const scanout_source_t *src, const display_rect_t *damage,
                                size_t damage_count);

#ifdef __cplusplus
}
#endif
