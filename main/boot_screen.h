// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

/* Boot splash and touch-first game selector (#71), presented through the
 * board display contract before ScummVM starts. */

#include <stdbool.h>

#include "esp_err.h"
#include "game_catalog.h"

#ifdef __cplusplus
extern "C" {
#endif

/* Draw the splash with build info. The board turns the backlight on with the
 * first successful present, so this is the first visible image. */
esp_err_t boot_screen_splash(void);

/* Show the selector for game_catalog and block until an available game is
 * chosen by touch, keyboard or serial input; returns its catalog index. A tap
 * (release before BOOT_UI_HOLD_MS) sets *continue_save; a hold clears it. */
size_t boot_screen_select(const game_presence_t *presence, bool *continue_save);

/* Draw the splash with a loading cue for the chosen game in place of the
 * build info. It stays on the panel until the game's first frame. */
esp_err_t boot_screen_loading(const char *title);

/* Redraw the splash with two message lines and the ScummVM credit, hold it
 * briefly so it can be read, then free the canvas. Called from the ScummVM
 * task before the engine draws its first frame. */
void boot_screen_notice(const char *line1, const char *line2);

/* Free the canvas. The last image stays on the panel until ScummVM draws. */
void boot_screen_release(void);

#ifdef __cplusplus
}
#endif
