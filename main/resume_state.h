// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

// Resume records (#68, #71): one small file per game naming the save file
// the backend last committed during gameplay. Every boot shows the game
// selector; choosing a game consults only that game's record (see
// resume_decide). Pure POSIX so host tests can run it; the ScummVM glue lives
// in scummvm_backend.cpp.
//
// Format, one "key=value" per line in this order:
//   game=<scummvm game id>
//   path=<absolute game data directory, may be empty>
//   save=<save file name or RESUME_MARKER_TITLE>
//   attempt=1   (optional: a resume was started and has not reached gameplay)
// A legacy single-line record (#68: just the save name) reads as game "eob"
// with an empty path.

#include <stdbool.h>
#include <stddef.h>

#define RESUME_NAME_MAX 64
#define RESUME_GAME_MAX 16
#define RESUME_PATH_MAX 160
#define RESUME_LEGACY_GAME "eob"
#define RESUME_RECORD_DIR "/scummvm-data"
// Single record shared by all games before per-game records (#68, #71 v1).
// Still read for its own game while that game has no per-game record.
#define RESUME_LEGACY_PATH "/scummvm-data/resume-save"
// "No resume target": written when Game auto save is toggled, so switching it
// back On never resurrects an older save. Not a save name, which always ends
// in ".<digits>". Legacy records may also hold it from a quit to the title.
#define RESUME_MARKER_TITLE "title"

typedef struct {
    char game[RESUME_GAME_MAX];
    char path[RESUME_PATH_MAX];
    char save[RESUME_NAME_MAX];
    bool attempt;
} resume_record_t;

typedef enum {
    RESUME_WRITE_ERROR = -1,
    RESUME_WRITE_UNCHANGED = 0,
    RESUME_WRITE_WRITTEN = 1,
} resume_write_t;

// Outcome of choosing a game in the selector. Only RESUME_LOAD loads a save;
// everything else starts the game's normal intro and title.
typedef enum {
    RESUME_LOAD = 0,
    RESUME_SKIP_DISABLED,     // Game auto save is Off
    RESUME_SKIP_NO_RECORD,    // no readable record for this game
    RESUME_SKIP_OTHER_GAME,   // (legacy) record names another game
    RESUME_SKIP_NO_SAVE,      // record holds RESUME_MARKER_TITLE
    RESUME_SKIP_ATTEMPT,      // the previous resume never reached gameplay
    RESUME_SKIP_CRASH,        // this boot followed a panic or watchdog reset
    RESUME_SKIP_UNUSABLE,     // save missing, unreadable or not this game's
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
// Writes <file>.tmp, syncs it and renames it over <file>, so an interrupted
// write leaves the previous record intact. Skips the write if unchanged.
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
// Decides what choosing `game` does. `record` is NULL without a readable
// record. `usable` is only called for a candidate save. On RESUME_LOAD,
// *slot is the save slot.
resume_decision_t resume_decide(bool enabled, const resume_record_t *record, const char *game,
                                bool crash_reset, resume_usable_fn usable, void *context,
                                int *slot);
const char *resume_decision_name(resume_decision_t decision);
#ifdef __cplusplus
}
#endif
