// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <stdbool.h>

#include "esp_err.h"

#ifdef __cplusplus
extern "C" {
#endif

/* Start ScummVM on `game` (a ScummVM game id from game_catalog) whose data is
 * in the absolute directory `path`. `continue_save` (a tap in the selector)
 * loads the game's last save where resume is built in; false (a hold) starts
 * it normally. Never returns control to the boot screen: quitting the game
 * restarts the device into the selector (#71). */
esp_err_t scummvm_backend_start(const char *game, const char *path, bool continue_save);

#ifdef __cplusplus
}
#endif
