// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

// Resume-on-boot record (#68, #71): a small file naming the game, its data
// directory and the save file the backend last committed, so the next boot
// can skip the game selector and load it. Pure POSIX so host tests can run
// it; the ScummVM glue lives in scummvm_backend.cpp.
//
// Format, one "key=value" per line in this order:
//   game=<scummvm game id>
//   path=<absolute game data directory, may be empty>
//   save=<save file name or RESUME_MARKER_TITLE>
// A legacy single-line record (#68: just the save name) reads as game "eob"
// with an empty path.

#include <stdbool.h>
#include <stddef.h>

#define RESUME_NAME_MAX 64
#define RESUME_GAME_MAX 16
#define RESUME_PATH_MAX 160
#define RESUME_LEGACY_GAME "eob"
#define RESUME_RECORD_PATH "/scummvm-data/resume-save"
// Save content after returning to the title in-process: boot to that title
// without the intro. Not a save name, which always ends in ".<digits>".
#define RESUME_MARKER_TITLE "title"

typedef struct {
    char game[RESUME_GAME_MAX];
    char path[RESUME_PATH_MAX];
    char save[RESUME_NAME_MAX];
} resume_record_t;

typedef enum {
    RESUME_WRITE_ERROR = -1,
    RESUME_WRITE_UNCHANGED = 0,
    RESUME_WRITE_WRITTEN = 1,
} resume_write_t;

#ifdef __cplusplus
extern "C" {
#endif
// A plain save file name: 1..RESUME_NAME_MAX-1 of [A-Za-z0-9._-], no "." or "..".
bool resume_name_valid(const char *name);
// Slot from a "<target>.<digits>" name (1-4 digits); false otherwise.
bool resume_slot_from_name(const char *name, int *slot);
// A ScummVM game id: 1..RESUME_GAME_MAX-1 of [a-z0-9].
bool resume_game_valid(const char *game);
// Empty, or an absolute path of printable ASCII without "." or ".." parts,
// shorter than RESUME_PATH_MAX.
bool resume_path_valid(const char *path);
// Reads the record; false if missing, unreadable or malformed.
bool resume_record_read(const char *file, resume_record_t *record);
// Writes <file>.tmp, syncs it and renames it over <file>, so an interrupted
// write leaves the previous record intact. Skips the write if unchanged.
resume_write_t resume_record_write(const char *file, const resume_record_t *record);
// Removes the record; true if it is absent afterwards.
bool resume_record_clear(const char *file);
#ifdef __cplusplus
}
#endif
