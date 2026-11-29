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

bool resume_marker_read(const char *path, char *name, size_t size)
{
    if (!size) return false;
    name[0] = '\0';
    int fd = open(path, O_RDONLY);
    if (fd < 0) return false;
    char buffer[RESUME_NAME_MAX + 1];
    ssize_t total = 0;
    while (total < (ssize_t)sizeof(buffer)) {
        ssize_t n = read(fd, buffer + total, sizeof(buffer) - (size_t)total);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) break;
        total += n;
    }
    close(fd);
    if (total <= 0 || total == (ssize_t)sizeof(buffer)) return false;
    while (total && (buffer[total - 1] == '\n' || buffer[total - 1] == '\r')) --total;
    buffer[total] = '\0';
    if (strlen(buffer) != (size_t)total || !resume_name_valid(buffer) || (size_t)total >= size)
        return false;
    memcpy(name, buffer, (size_t)total + 1);
    return true;
}

resume_write_t resume_marker_write(const char *path, const char *name)
{
    if (!resume_name_valid(name)) return RESUME_WRITE_ERROR;
    char current[RESUME_NAME_MAX];
    if (resume_marker_read(path, current, sizeof(current)) && !strcmp(current, name))
        return RESUME_WRITE_UNCHANGED;

    char temp[256];
    if (snprintf(temp, sizeof(temp), "%s.tmp", path) >= (int)sizeof(temp)) return RESUME_WRITE_ERROR;
    int fd = open(temp, O_WRONLY | O_CREAT | O_TRUNC, 0666);
    if (fd < 0) return RESUME_WRITE_ERROR;
    char line[RESUME_NAME_MAX + 1];
    size_t length = (size_t)snprintf(line, sizeof(line), "%s\n", name);
    size_t written = 0;
    bool ok = true;
    while (written < length) {
        ssize_t n = write(fd, line + written, length - written);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) {
            ok = false;
            break;
        }
        written += (size_t)n;
    }
    if (ok && fsync(fd) != 0) ok = false;
    if (close(fd) != 0) ok = false;
    if (!ok || rename(temp, path) != 0) {
        unlink(temp);
        return RESUME_WRITE_ERROR;
    }
    return RESUME_WRITE_WRITTEN;
}

bool resume_marker_clear(const char *path)
{
    return unlink(path) == 0 || errno == ENOENT;
}
