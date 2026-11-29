// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

/* Supported games for the boot selector (#71) and a cheap SD card presence
 * check. Pure POSIX so host tests run the production scan. ScummVM's own
 * detection still decides the exact variant when the game starts. */

#include <stdbool.h>
#include <stddef.h>

#include "resume_state.h"

enum { GAME_SCAN_DEPTH = 2, GAME_CATALOG_MAX = 8 };

typedef struct {
    const char *id;            /* ScummVM game id; also names tile-<id>.png */
    const char *title;         /* logs and the fallback tile without art */
    const char *const *markers;/* NULL-terminated file names; any one marks the game */
} game_info_t;

typedef struct {
    bool found;
    char path[RESUME_PATH_MAX]; /* directory holding a marker */
} game_presence_t;

#ifdef __cplusplus
extern "C" {
#endif

extern const game_info_t game_catalog[];
extern const size_t game_catalog_count;

/* Index of `id` in game_catalog, or -1. */
int game_catalog_find(const char *id);

/* True if `dir` directly contains one of the game's marker files
 * (case-insensitive). */
bool game_catalog_dir_has_game(const char *dir, size_t game);

/* Search `root` and its subdirectories up to GAME_SCAN_DEPTH levels for every
 * game. Directories are visited in name order (case-insensitive) and the
 * first match per game wins, so the result does not depend on readdir order.
 * `out` has game_catalog_count entries. Returns the number of games found. */
size_t game_catalog_scan(const char *root, game_presence_t *out);

#ifdef __cplusplus
}
#endif
