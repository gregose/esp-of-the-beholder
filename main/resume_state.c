// SPDX-License-Identifier: GPL-3.0-or-later
#include "resume_state.h"

#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

bool resume_name_valid(const char *name)
{
    if (!name) return false;
    size_t length = strlen(name);
    if (!length || length >= RESUME_NAME_MAX) return false;
    if (!strcmp(name, ".") || !strcmp(name, "..")) return false;
    for (size_t i = 0; i < length; ++i) {
        char c = name[i];
        if (!((c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') ||
              c == '.' || c == '_' || c == '-'))
            return false;
    }
    return true;
}

bool resume_slot_from_name(const char *name, int *slot)
{
    if (!resume_name_valid(name)) return false;
    const char *dot = strrchr(name, '.');
    if (!dot || dot == name) return false;
    size_t digits = strlen(dot + 1);
    if (digits < 1 || digits > 4) return false;
    int value = 0;
    for (const char *p = dot + 1; *p; ++p) {
        if (*p < '0' || *p > '9') return false;
        value = value * 10 + (*p - '0');
    }
    *slot = value;
    return true;
}

bool resume_game_valid(const char *game)
{
    if (!game) return false;
    size_t length = strlen(game);
    if (!length || length >= RESUME_GAME_MAX) return false;
    for (size_t i = 0; i < length; ++i) {
        if (!((game[i] >= 'a' && game[i] <= 'z') || (game[i] >= '0' && game[i] <= '9')))
            return false;
    }
    return true;
}

bool resume_path_valid(const char *path)
{
    if (!path) return false;
    size_t length = strlen(path);
    if (!length) return true;
    if (length >= RESUME_PATH_MAX || path[0] != '/') return false;
    for (size_t i = 0; i < length; ++i) {
        if (path[i] < 0x20 || path[i] > 0x7e) return false;
    }
    for (const char *part = path; part; ) {
        part++;
        const char *end = strchr(part, '/');
        size_t n = end ? (size_t)(end - part) : strlen(part);
        if ((n == 1 && part[0] == '.') || (n == 2 && part[0] == '.' && part[1] == '.'))
            return false;
        part = end;
    }
    return true;
}

static bool record_valid(const resume_record_t *record)
{
    return resume_game_valid(record->game) && resume_path_valid(record->path) &&
           resume_name_valid(record->save);
}

// Copies the value of "<key>=<value>\n" at *cursor and advances past it.
static bool take_line(char **cursor, const char *key, char *out, size_t size)
{
    size_t key_length = strlen(key);
    if (strncmp(*cursor, key, key_length) || (*cursor)[key_length] != '=') return false;
    char *value = *cursor + key_length + 1;
    char *end = strchr(value, '\n');
    if (!end) return false;
    size_t length = (size_t)(end - value);
    if (length && value[length - 1] == '\r') --length;
    if (length >= size) return false;
    memcpy(out, value, length);
    out[length] = '\0';
    *cursor = end + 1;
    return true;
}

enum { RECORD_FILE_MAX = RESUME_GAME_MAX + RESUME_PATH_MAX + RESUME_NAME_MAX + 32 };

bool resume_record_read(const char *file, resume_record_t *record)
{
    memset(record, 0, sizeof(*record));
    int fd = open(file, O_RDONLY);
    if (fd < 0) return false;
    char buffer[RECORD_FILE_MAX + 1];
    ssize_t total = 0;
    while (total < RECORD_FILE_MAX) {
        ssize_t n = read(fd, buffer + total, (size_t)(RECORD_FILE_MAX - total));
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) break;
        total += n;
    }
    close(fd);
    if (total <= 0 || total == RECORD_FILE_MAX) return false;
    buffer[total] = '\0';
    if (strlen(buffer) != (size_t)total) return false;
    resume_record_t parsed = {0};
    if (!strncmp(buffer, "game=", 5)) {
        if (buffer[total - 1] != '\n') return false;
        char *cursor = buffer;
        if (!take_line(&cursor, "game", parsed.game, sizeof(parsed.game)) ||
            !take_line(&cursor, "path", parsed.path, sizeof(parsed.path)) ||
            !take_line(&cursor, "save", parsed.save, sizeof(parsed.save)))
            return false;
        if (*cursor) {
            char attempt[2];
            if (!take_line(&cursor, "attempt", attempt, sizeof(attempt)) ||
                strcmp(attempt, "1") || *cursor)
                return false;
            parsed.attempt = true;
        }
    } else {
        while (total && (buffer[total - 1] == '\n' || buffer[total - 1] == '\r')) --total;
        buffer[total] = '\0';
        if ((size_t)total >= sizeof(parsed.save)) return false;
        strcpy(parsed.game, RESUME_LEGACY_GAME);
        memcpy(parsed.save, buffer, (size_t)total + 1);
    }
    if (!record_valid(&parsed)) return false;
    *record = parsed;
    return true;
}

resume_write_t resume_record_write(const char *file, const resume_record_t *record)
{
    if (!record || !record_valid(record)) return RESUME_WRITE_ERROR;
    char text[RECORD_FILE_MAX];
    int length = snprintf(text, sizeof(text), "game=%s\npath=%s\nsave=%s\n%s",
                          record->game, record->path, record->save,
                          record->attempt ? "attempt=1\n" : "");
    if (length < 0 || length >= (int)sizeof(text)) return RESUME_WRITE_ERROR;
    char current[RECORD_FILE_MAX + 1];
    int fd = open(file, O_RDONLY);
    if (fd >= 0) {
        ssize_t total = 0;
        while (total < (ssize_t)sizeof(current)) {
            ssize_t n = read(fd, current + total, sizeof(current) - (size_t)total);
            if (n < 0 && errno == EINTR) continue;
            if (n <= 0) break;
            total += n;
        }
        close(fd);
        if (total == length && !memcmp(current, text, (size_t)length)) return RESUME_WRITE_UNCHANGED;
    }

    char temp[256];
    if (snprintf(temp, sizeof(temp), "%s.tmp", file) >= (int)sizeof(temp)) return RESUME_WRITE_ERROR;
    fd = open(temp, O_WRONLY | O_CREAT | O_TRUNC, 0666);
    if (fd < 0) return RESUME_WRITE_ERROR;
    size_t written = 0;
    bool ok = true;
    while (written < (size_t)length) {
        ssize_t n = write(fd, text + written, (size_t)length - written);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) {
            ok = false;
            break;
        }
        written += (size_t)n;
    }
    if (ok && fsync(fd) != 0) ok = false;
    if (close(fd) != 0) ok = false;
    if (!ok || rename(temp, file) != 0) {
        unlink(temp);
        return RESUME_WRITE_ERROR;
    }
    return RESUME_WRITE_WRITTEN;
}

bool resume_record_clear(const char *file)
{
    return unlink(file) == 0 || errno == ENOENT;
}

bool resume_record_file(char *out, size_t size, const char *dir, const char *game)
{
    if (!out || !dir || !resume_game_valid(game)) return false;
    int length = snprintf(out, size, "%s/resume-%s", dir, game);
    return length > 0 && (size_t)length < size;
}

bool resume_record_load(const char *dir, const char *legacy, const char *game,
                        resume_record_t *record)
{
    char file[256];
    memset(record, 0, sizeof(*record));
    if (!resume_record_file(file, sizeof(file), dir, game)) return false;
    if (resume_record_read(file, record)) return true;
    if (access(file, F_OK) == 0 || errno != ENOENT) return false;
    return legacy && resume_record_read(legacy, record);
}

resume_decision_t resume_decide(bool enabled, const resume_record_t *record, const char *game,
                                bool crash_reset, resume_usable_fn usable, void *context,
                                int *slot)
{
    if (!enabled) return RESUME_SKIP_DISABLED;
    if (!record) return RESUME_SKIP_NO_RECORD;
    if (!game || strcmp(record->game, game)) return RESUME_SKIP_OTHER_GAME;
    if (!strcmp(record->save, RESUME_MARKER_TITLE)) return RESUME_SKIP_NO_SAVE;
    if (record->attempt) return RESUME_SKIP_ATTEMPT;
    if (crash_reset) return RESUME_SKIP_CRASH;
    int parsed;
    if (!resume_slot_from_name(record->save, &parsed) || !usable ||
        !usable(record->save, parsed, context))
        return RESUME_SKIP_UNUSABLE;
    if (slot) *slot = parsed;
    return RESUME_LOAD;
}

const char *resume_decision_name(resume_decision_t decision)
{
    switch (decision) {
    case RESUME_LOAD: return "resuming";
    case RESUME_SKIP_DISABLED: return "game auto save is off";
    case RESUME_SKIP_NO_RECORD: return "no resume save";
    case RESUME_SKIP_OTHER_GAME: return "resume save belongs to another game";
    case RESUME_SKIP_NO_SAVE: return "no resume save since auto save was toggled";
    case RESUME_SKIP_ATTEMPT: return "previous resume did not reach gameplay";
    case RESUME_SKIP_CRASH: return "boot followed a crash";
    case RESUME_SKIP_UNUSABLE: return "resume save is missing or unreadable";
    }
    return "unknown";
}
