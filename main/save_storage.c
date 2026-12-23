// SPDX-License-Identifier: GPL-3.0-or-later
#include "save_storage.h"

#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

static bool under(const char *path, const char *root)
{
    size_t length = strlen(root);
    return !strncmp(path, root, length) && (path[length] == '\0' || path[length] == '/');
}

static bool parts_valid(const char *path)
{
    if (!path || path[0] != '/') return false;
    for (const char *part = path + 1;;) {
        const char *end = strchr(part, '/');
        size_t n = end ? (size_t)(end - part) : strlen(part);
        if (!n && end) return false;
        if ((n == 1 && part[0] == '.') || (n == 2 && part[0] == '.' && part[1] == '.'))
            return false;
        if (!end) return true;
        part = end + 1;
    }
}

bool save_storage_write_allowed(const char *path)
{
    if (!parts_valid(path) || strlen(path) >= SAVE_STORAGE_PATH_MAX) return false;
    return under(path, SAVE_STORAGE_ROOT) || under(path, SAVE_STORAGE_INTERNAL_ROOT);
}

bool save_storage_on_card(const char *path)
{
    return path && under(path, SAVE_STORAGE_SD_MOUNT);
}

bool save_storage_sibling(char *out, size_t size, const char *path, const char *suffix)
{
    int length = snprintf(out, size, "%s%s", path, suffix);
    return length > 0 && (size_t)length < size;
}

static bool exists(const char *path)
{
    struct stat info;
    return stat(path, &info) == 0;
}

static int unlink_absent(const char *path)
{
    return unlink(path) == 0 || errno == ENOENT ? 0 : -1;
}

// "<path>.new" is complete: move `path` to "<path>.bak", then publish it.
static int publish_new(const char *path, const char *fresh)
{
    char backup[SAVE_STORAGE_PATH_MAX];
    if (!save_storage_sibling(backup, sizeof(backup), path, ".bak")) {
        errno = ENAMETOOLONG;
        return -1;
    }
    if (exists(path)) {
        if (unlink_absent(backup) != 0 || rename(path, backup) != 0) return -1;
    }
    return rename(fresh, path);
}

int save_storage_commit(const char *path)
{
    char temp[SAVE_STORAGE_PATH_MAX], fresh[SAVE_STORAGE_PATH_MAX];
    if (!save_storage_write_allowed(path)) {
        errno = EACCES;
        return -1;
    }
    if (!save_storage_sibling(temp, sizeof(temp), path, ".tmp") ||
        !save_storage_sibling(fresh, sizeof(fresh), path, ".new")) {
        errno = ENAMETOOLONG;
        return -1;
    }
    if (unlink_absent(fresh) != 0 || rename(temp, fresh) != 0) return -1;
    return publish_new(path, fresh);
}

static int write_all(int fd, const void *data, size_t size)
{
    size_t written = 0;
    while (written < size) {
        ssize_t n = write(fd, (const char *)data + written, size - written);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) {
            if (n == 0) errno = ENOSPC;
            return -1;
        }
        written += (size_t)n;
    }
    return 0;
}

static int open_temp(const char *path, char *temp, size_t size)
{
    if (!save_storage_write_allowed(path)) {
        errno = EACCES;
        return -1;
    }
    if (!save_storage_sibling(temp, size, path, ".tmp")) {
        errno = ENAMETOOLONG;
        return -1;
    }
    return open(temp, O_WRONLY | O_CREAT | O_TRUNC, 0666);
}

static int finish_temp(int fd, const char *temp, const char *path, bool ok)
{
    int error = 0;
    if (ok && fsync(fd) != 0) {
        ok = false;
        error = errno;
    }
    if (close(fd) != 0 && ok) {
        ok = false;
        error = errno;
    }
    if (ok && save_storage_commit(path) == 0) return 0;
    if (ok) error = errno;
    unlink(temp);
    errno = error ? error : EIO;
    return -1;
}

int save_storage_write_file(const char *path, const void *data, size_t size)
{
    char temp[SAVE_STORAGE_PATH_MAX];
    int fd = open_temp(path, temp, sizeof(temp));
    if (fd < 0) return -1;
    bool ok = write_all(fd, data, size) == 0;
    int error = errno;
    int result = finish_temp(fd, temp, path, ok);
    if (!ok) errno = error;
    return result;
}

int save_storage_copy_file(const char *from, const char *to)
{
    int in = open(from, O_RDONLY);
    if (in < 0) return -1;
    char temp[SAVE_STORAGE_PATH_MAX];
    int out = open_temp(to, temp, sizeof(temp));
    if (out < 0) {
        int error = errno;
        close(in);
        errno = error;
        return -1;
    }
    char buffer[2048];
    bool ok = true;
    int error = 0;
    for (;;) {
        ssize_t n = read(in, buffer, sizeof(buffer));
        if (n < 0 && errno == EINTR) continue;
        if (n < 0 || (n > 0 && write_all(out, buffer, (size_t)n) != 0)) {
            ok = false;
            error = errno;
            break;
        }
        if (n == 0) break;
    }
    close(in);
    int result = finish_temp(out, temp, to, ok);
    if (!ok) errno = error;
    return result;
}

int save_storage_remove(const char *path)
{
    static const char *const suffixes[] = {".new", ".tmp", ".bak"};
    if (!save_storage_write_allowed(path)) {
        errno = EACCES;
        return -1;
    }
    int result = unlink_absent(path);
    int error = errno;
    for (size_t i = 0; i < sizeof(suffixes) / sizeof(suffixes[0]); ++i) {
        char companion[SAVE_STORAGE_PATH_MAX];
        if (save_storage_sibling(companion, sizeof(companion), path, suffixes[i]))
            unlink_absent(companion);
    }
    errno = error;
    return result;
}

static bool has_suffix(const char *name, const char *suffix, size_t *base)
{
    size_t length = strlen(name), n = strlen(suffix);
    if (length <= n || strcmp(name + length - n, suffix)) return false;
    *base = length - n;
    return true;
}

int save_storage_recover(const char *dir)
{
    DIR *directory = opendir(dir);
    if (!directory) return -1;
    // Collect first: renaming while iterating a FAT directory may skip entries.
    enum { MAX_PENDING = 32 };
    char pending[MAX_PENDING][SAVE_STORAGE_PATH_MAX];
    bool fresh[MAX_PENDING];
    size_t count = 0;
    struct dirent *entry;
    while ((entry = readdir(directory)) != NULL && count < MAX_PENDING) {
        size_t base;
        bool is_new = has_suffix(entry->d_name, ".new", &base);
        if (!is_new && !has_suffix(entry->d_name, ".tmp", &base)) continue;
        int length = snprintf(pending[count], sizeof(pending[count]), "%s/%.*s", dir,
                              (int)base, entry->d_name);
        if (length <= 0 || (size_t)length >= sizeof(pending[count])) continue;
        fresh[count++] = is_new;
    }
    closedir(directory);
    int repaired = 0;
    // Delete incomplete ".tmp" files, then publish complete ".new" files.
    for (int pass = 0; pass < 2; ++pass) {
        for (size_t i = 0; i < count; ++i) {
            if (fresh[i] != (pass == 1) || !save_storage_write_allowed(pending[i])) continue;
            char companion[SAVE_STORAGE_PATH_MAX];
            if (!save_storage_sibling(companion, sizeof(companion), pending[i],
                                      fresh[i] ? ".new" : ".tmp"))
                continue;
            if (fresh[i] ? publish_new(pending[i], companion) == 0 : unlink(companion) == 0)
                ++repaired;
        }
    }
    return repaired;
}

static int make_directory(const char *path)
{
    struct stat info;
    if (stat(path, &info) == 0) {
        if (S_ISDIR(info.st_mode)) return 0;
        errno = ENOTDIR;
        return -1;
    }
    if (!save_storage_write_allowed(path)) {
        errno = EACCES;
        return -1;
    }
    return mkdir(path, 0777) == 0 || errno == EEXIST ? 0 : -1;
}

int save_storage_prepare(const char *dir)
{
    if (!dir || !under(dir, SAVE_STORAGE_ROOT)) {
        errno = EACCES;
        return -1;
    }
    if (make_directory(SAVE_STORAGE_ROOT) != 0) return -1;
    char path[SAVE_STORAGE_PATH_MAX];
    if (strlen(dir) >= sizeof(path)) {
        errno = ENAMETOOLONG;
        return -1;
    }
    strcpy(path, dir);
    for (char *slash = path + strlen(SAVE_STORAGE_ROOT) + 1; *slash; ++slash) {
        if (*slash != '/') continue;
        *slash = '\0';
        int result = make_directory(path);
        *slash = '/';
        if (result != 0) return -1;
    }
    return make_directory(path);
}

// "resume-<game>"; the legacy shared "resume-save" stays on internal flash.
static bool record_name(const char *name)
{
    if (strncmp(name, "resume-", 7) || !strcmp(name, "resume-save") || !name[7] || strlen(name + 7) >= 16) return false;
    for (const char *p = name + 7; *p; ++p) {
        if (!((*p >= 'a' && *p <= 'z') || (*p >= '0' && *p <= '9'))) return false;
    }
    return true;
}

static bool save_name(const char *name)
{
    size_t base;
    if (name[0] == '.' || has_suffix(name, ".tmp", &base) || has_suffix(name, ".new", &base) ||
        has_suffix(name, ".bak", &base))
        return false;
    for (const char *p = name; *p; ++p) {
        if (!((*p >= 'a' && *p <= 'z') || (*p >= 'A' && *p <= 'Z') || (*p >= '0' && *p <= '9') ||
              *p == '.' || *p == '_' || *p == '-'))
            return false;
    }
    return true;
}

static void migrate_dir(const char *from, const char *to, bool records, save_migration_t *result)
{
    DIR *directory = opendir(from);
    if (!directory) {
        if (errno != ENOENT) ++result->failed;
        return;
    }
    struct dirent *entry;
    while ((entry = readdir(directory)) != NULL) {
        const char *name = entry->d_name;
        if (records ? !record_name(name) : !save_name(name)) continue;
        char source[SAVE_STORAGE_PATH_MAX], target[SAVE_STORAGE_PATH_MAX];
        if (snprintf(source, sizeof(source), "%s/%s", from, name) >= (int)sizeof(source) ||
            snprintf(target, sizeof(target), "%s/%s", to, name) >= (int)sizeof(target)) {
            ++result->failed;
            continue;
        }
        struct stat info;
        if (stat(source, &info) != 0 || !S_ISREG(info.st_mode)) continue;
        if (exists(target)) {
            ++result->kept;
        } else if (save_storage_copy_file(source, target) == 0) {
            ++result->copied;
        } else {
            ++result->failed;
        }
    }
    closedir(directory);
}

save_migration_result_t save_storage_migrate(const char *legacy_saves, const char *legacy_records,
                                             const char *dir, const char *marker,
                                             save_migration_t *result)
{
    save_migration_t counts = {0};
    if (result) *result = counts;
    if (exists(marker)) return SAVE_MIGRATION_ALREADY_DONE;
    if (save_storage_prepare(dir) != 0) return SAVE_MIGRATION_NO_CARD;
    migrate_dir(legacy_saves, dir, false, &counts);
    migrate_dir(legacy_records, dir, true, &counts);
    if (result) *result = counts;
    if (counts.failed) return SAVE_MIGRATION_INCOMPLETE;
    static const char text[] = "saves copied to " SAVE_STORAGE_DIR "\n";
    if (save_storage_write_file(marker, text, sizeof(text) - 1) != 0)
        return SAVE_MIGRATION_INCOMPLETE;
    return SAVE_MIGRATION_DONE;
}
