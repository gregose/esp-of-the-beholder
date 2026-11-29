// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include "esp_err.h"

#ifdef __cplusplus
extern "C" {
#endif

/* Start ScummVM on `game` (a ScummVM game id from game_catalog) whose data is
 * in the absolute directory `path`. Never returns control to the boot screen:
 * quitting the game restarts the device into the selector (#71). */
esp_err_t scummvm_backend_start(const char *game, const char *path);

#ifdef __cplusplus
}
#endif
