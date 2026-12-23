// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

// Selector last-save records (#71): one small file per game naming the save file
// most recently written during that game's gameplay (manual or autosave, any
// slot). Every boot shows the game selector; tapping a game continues that
// save (see resume_decide), holding it starts the game normally. Pure POSIX
// so host tests can run it; the ScummVM glue lives in scummvm_backend.cpp.
// The resume_* API and on-disk names preserve the earlier #68 format; this
// module neither creates periodic autosaves nor reads their On/Off preference.
//
// Format, one "key=value" per line in this order:
//   game=<scummvm game id>
//   path=<absolute game data directory, may be empty>
//   save=<save file name or RESUME_MARKER_TITLE>
// An optional trailing "attempt=1" line from #71 v2 firmware is accepted and
// ignored.
// A legacy single-line record (#68: just the save name) reads as game "eob"
// with an empty path.

#include <stdbool.h>
#include <stddef.h>

#include "save_storage.h"

#define RESUME_NAME_MAX 64
#define RESUME_GAME_MAX 16
#define RESUME_PATH_MAX 160
#define RESUME_LEGACY_GAME "eob"
// Records live with the saves on the card (#83); save_storage_migrate()
// copies per-game records from internal flash once.
#define RESUME_RECORD_DIR SAVE_STORAGE_DIR
// Single record shared by all games before per-game records (#68, #71 v1).
// Still read from internal flash for its own game while that game has no
// per-game record.
#define RESUME_LEGACY_PATH SAVE_STORAGE_INTERNAL_ROOT "/resume-save"
// "No resume target", written by #68 and #71 v2 firmware when Game auto save
// was toggled or the game quit to its title. Not a save name, which always
// ends in ".<digits>"; read as "no record".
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

// Outcome of tapping a game in the selector ("continue last save").
typedef enum {
    RESUME_LOAD_RECORD = 0, // load the save named by the game's record
    RESUME_LOAD_AUTOSAVE,   // no record yet: load the game's existing autosave
    RESUME_START_NO_SAVE,   // nothing to continue: start normally (intro)
    RESUME_START_UNUSABLE,  // recorded save missing, unreadable or another
                            // target's: say so and open the title
} resume_decision_t;

// Whether `save` (slot `slot`) is a readable save of the running game.
typedef bool (*resume_usable_fn)(const char *save, int slot, void *context);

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
// Writes the record with save_storage_write_file(), so an interrupted write
// leaves the previous record intact. Skips the write if unchanged. Fails for
// a file the firmware may not write (save_storage_write_allowed).
resume_write_t resume_record_write(const char *file, const resume_record_t *record);
// Removes the record; true if it is absent afterwards.
bool resume_record_clear(const char *file);
// "<dir>/resume-<game>"; false if the game id is invalid or it does not fit.
bool resume_record_file(char *out, size_t size, const char *dir, const char *game);
// Reads the game's record from `dir`; without one (file absent), falls back
// to the legacy record at `legacy` whatever game it names. False if neither
// is readable.
bool resume_record_load(const char *dir, const char *legacy, const char *game,
                        resume_record_t *record);
// Decides what tapping `game` does. `record` is NULL without a readable
// record. `autosave` is the game's autosave file name, or NULL. `usable` is
// only called for a candidate save. When a save is to be loaded, *slot is its
// slot.
resume_decision_t resume_decide(const resume_record_t *record, const char *game,
                                const char *autosave, resume_usable_fn usable, void *context,
                                int *slot);
const char *resume_decision_name(resume_decision_t decision);
#ifdef __cplusplus
}
#endif
