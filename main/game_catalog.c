// SPDX-License-Identifier: GPL-3.0-or-later
#include "game_catalog.h"

#include <dirent.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <sys/stat.h>

/* DOS releases; the markers are the files ScummVM's Kyra detection table
 * keys on (third_party/scummvm/engines/kyra/detection_tables.h). */
static const char *const eob_markers[] = {"EOBDATA3.PAK", NULL};
static const char *const eob2_markers[] = {"LEVEL15.INF", NULL};

/* Shown in this order. Add later games (#17, #20, #79) here with a tile. */
const game_info_t game_catalog[] = {
    {"eob", "Eye of the Beholder", eob_markers},
    {"eob2", "Eye of the Beholder II", eob2_markers},
};
const size_t game_catalog_count = sizeof(game_catalog) / sizeof(game_catalog[0]);
_Static_assert(sizeof(game_catalog) / sizeof(game_catalog[0]) <= GAME_CATALOG_MAX,
               "raise GAME_CATALOG_MAX");

int game_catalog_find(const char *id)
{
    for (size_t i = 0; id && i < game_catalog_count; ++i) {
        if (!strcmp(game_catalog[i].id, id)) return (int)i;
    }
    return -1;
}

static bool is_marker(const char *name, size_t game)
{
    for (const char *const *m = game_catalog[game].markers; *m; ++m) {
        if (!strcasecmp(name, *m)) return true;
    }
    return false;
}

static bool is_directory(const char *parent, const struct dirent *e);

bool game_catalog_dir_has_game(const char *dir, size_t game)
{
    if (game >= game_catalog_count) return false;
    DIR *d = opendir(dir);
    if (!d) return false;
    bool found = false;
    struct dirent *e;
    while (!found && (e = readdir(d)))
        found = is_marker(e->d_name, game) && !is_directory(dir, e);
    closedir(d);
    return found;
}

static int compare_names(const void *a, const void *b)
{
    return strcasecmp(*(char *const *)a, *(char *const *)b);
}

static bool is_directory(const char *parent, const struct dirent *e)
{
#ifdef DT_DIR
    if (e->d_type == DT_DIR) return true;
    if (e->d_type != DT_UNKNOWN) return false;
#endif
    char path[RESUME_PATH_MAX];
    struct stat st;
    return snprintf(path, sizeof(path), "%s/%s", parent, e->d_name) < (int)sizeof(path) &&
           stat(path, &st) == 0 && S_ISDIR(st.st_mode);
}

static void scan(const char *dir, int depth, game_presence_t *out, size_t *found)
{
    DIR *d = opendir(dir);
    if (!d) return;
    char **children = NULL;
    size_t count = 0, capacity = 0;
    struct dirent *e;
    while ((e = readdir(d))) {
        if (e->d_name[0] == '.') continue;
        bool directory = is_directory(dir, e);
        bool marker = false;
        for (size_t g = 0; !directory && g < game_catalog_count; ++g) {
            if (!out[g].found && is_marker(e->d_name, g) &&
                strlen(dir) < sizeof(out[g].path)) {
                out[g].found = true;
                strcpy(out[g].path, dir);
                ++*found;
                marker = true;
            }
        }
        if (marker || depth >= GAME_SCAN_DEPTH || !directory) continue;
        if (count == capacity) {
            size_t next = capacity ? capacity * 2 : 8;
            char **grown = realloc(children, next * sizeof(*children));
            if (!grown) break;
            children = grown;
            capacity = next;
        }
        if (!(children[count] = strdup(e->d_name))) break;
        ++count;
    }
    closedir(d);
    qsort(children, count, sizeof(*children), compare_names);
    for (size_t i = 0; i < count; ++i) {
        char path[RESUME_PATH_MAX];
        if (*found < game_catalog_count &&
            snprintf(path, sizeof(path), "%s/%s", dir, children[i]) < (int)sizeof(path) &&
            resume_path_valid(path))
            scan(path, depth + 1, out, found);
        free(children[i]);
    }
    free(children);
}

size_t game_catalog_scan(const char *root, game_presence_t *out)
{
    memset(out, 0, game_catalog_count * sizeof(*out));
    size_t found = 0;
    if (root) scan(root, 0, out, &found);
    return found;
}
