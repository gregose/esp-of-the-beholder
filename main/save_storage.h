// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

// Save storage on the microSD card (#83). Pure POSIX so host tests can run it;
// the ScummVM glue lives in posixesp-fs-factory.cpp and scummvm_backend.cpp.
//
// - Policy: the firmware writes only below SAVE_STORAGE_ROOT on the card and
//   below SAVE_STORAGE_INTERNAL_ROOT on internal flash. `games/` and the rest
//   of the card are never written.
// - Safe replacement: a file is written to "<file>.tmp", synced and closed,
//   then published by save_storage_commit(). FAT cannot rename over an
//   existing file, so the commit renames "<file>.tmp" to "<file>.new" (the
//   new contents are complete), replaces "<file>.bak" with the previous
//   "<file>" and finally renames "<file>.new" to "<file>". A power cut at any
//   point leaves either the previous or the new contents under "<file>", or a
//   complete "<file>.new" that save_storage_recover() publishes at boot.
// - One-time move: save_storage_migrate() copies saves and selector records
//   from internal flash to the card without overwriting anything there.

#include <stdbool.h>
#include <stddef.h>

// Host tests define the roots as temporary directories.
#ifndef SAVE_STORAGE_SD_MOUNT
#define SAVE_STORAGE_SD_MOUNT "/sdcard"
#endif
#ifndef SAVE_STORAGE_ROOT
#define SAVE_STORAGE_ROOT SAVE_STORAGE_SD_MOUNT "/beholder"
#endif
#define SAVE_STORAGE_DIR SAVE_STORAGE_ROOT "/saves"
#ifndef SAVE_STORAGE_INTERNAL_ROOT
#define SAVE_STORAGE_INTERNAL_ROOT "/scummvm-data"
#endif
// Where firmware before #83 kept saves and selector records.
#define SAVE_STORAGE_LEGACY_SAVES SAVE_STORAGE_INTERNAL_ROOT "/saves"
#define SAVE_STORAGE_LEGACY_RECORDS SAVE_STORAGE_INTERNAL_ROOT
// Present once the legacy saves were copied to a card.
#define SAVE_STORAGE_MIGRATED_MARKER SAVE_STORAGE_INTERNAL_ROOT "/saves-moved-to-sd"

#define SAVE_STORAGE_PATH_MAX 256

typedef struct {
    unsigned copied;  // copied to the card
    unsigned kept;    // already on the card; left untouched
    unsigned failed;  // could not be copied
} save_migration_t;

typedef enum {
    SAVE_MIGRATION_DONE = 0,      // everything copied or kept; marker written
    SAVE_MIGRATION_ALREADY_DONE,  // marker present; nothing touched
    SAVE_MIGRATION_INCOMPLETE,    // some files failed; retried next boot
    SAVE_MIGRATION_NO_CARD,       // destination not writable; retried next boot
} save_migration_result_t;

#ifdef __cplusplus
extern "C" {
#endif
// Whether the firmware may create, replace or remove `path`. `path` must be
// absolute and normalized; "." and ".." parts and empty parts are refused.
bool save_storage_write_allowed(const char *path);
// Whether `path` is on the card (SAVE_STORAGE_SD_MOUNT or below).
bool save_storage_on_card(const char *path);
// "<path><suffix>"; false if it does not fit.
bool save_storage_sibling(char *out, size_t size, const char *path, const char *suffix);
// Publishes the complete, synced and closed "<path>.tmp" as `path`, keeping
// the previous `path` as "<path>.bak". 0 on success, -1 (errno set) if `path`
// is not writable or a step failed; `path` then still holds the previous or
// the new contents.
int save_storage_commit(const char *path);
// Writes `data` to `path` through "<path>.tmp" and save_storage_commit().
int save_storage_write_file(const char *path, const void *data, size_t size);
// Copies `from` to `to` through "<to>.tmp" and save_storage_commit().
int save_storage_copy_file(const char *from, const char *to);
// Removes `path` with its ".bak", ".new" and ".tmp" companions. 0 if `path`
// is absent afterwards.
int save_storage_remove(const char *path);
// Finishes interrupted commits in `dir`: publishes complete "<file>.new"
// files and deletes incomplete "<file>.tmp" files. Returns the number of
// files repaired, or -1 if `dir` cannot be read.
int save_storage_recover(const char *dir);
// Creates SAVE_STORAGE_ROOT and `dir` (below it) if missing. 0 if `dir` is a
// directory afterwards.
int save_storage_prepare(const char *dir);
// Copies regular files from `legacy_saves` and "resume-<game>" records from
// `legacy_records` into `dir`, never overwriting a file already there. Writes
// `marker` once nothing failed.
save_migration_result_t save_storage_migrate(const char *legacy_saves, const char *legacy_records,
                                             const char *dir, const char *marker,
                                             save_migration_t *result);
#ifdef __cplusplus
}
#endif
