// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

// Resume-on-boot marker (#68): a small file naming the save file the backend
// last committed, so the next boot can load it. Pure POSIX so host tests can
// run it; the ScummVM glue lives in scummvm_backend.cpp.

#include <stdbool.h>
#include <stddef.h>

#define RESUME_NAME_MAX 64
// Marker content after a quit: boot to the title menu without the intro. Not
// a save name, which always ends in ".<digits>".
#define RESUME_MARKER_TITLE "title"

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
// Reads the marker; false if missing, unreadable or not a valid name.
bool resume_marker_read(const char *path, char *name, size_t size);
// Writes <path>.tmp, syncs it and renames it over <path>, so an interrupted
// write leaves the previous marker intact. Skips the write if unchanged.
resume_write_t resume_marker_write(const char *path, const char *name);
// Removes the marker; true if it is absent afterwards.
bool resume_marker_clear(const char *path);
#ifdef __cplusplus
}
#endif
