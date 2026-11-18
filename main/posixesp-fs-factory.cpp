/* ScummVM - Graphic Adventure Engine
 *
 * This program is free software: you can redistribute it and/or modify
 * it under the terms of the GNU General Public License as published by
 * the Free Software Foundation, either version 3 of the License, or
 * (at your option) any later version.
 */

#define FORBIDDEN_SYMBOL_EXCEPTION_unistd_h
#define FORBIDDEN_SYMBOL_EXCEPTION_mkdir
#define FORBIDDEN_SYMBOL_EXCEPTION_exit
#define FORBIDDEN_SYMBOL_EXCEPTION_random
#define FORBIDDEN_SYMBOL_EXCEPTION_srandom

#include "esp_log.h"

#include "posixesp-fs-factory.h"
#include "backends/fs/abstract-fs.h"
#include "backends/fs/posix/posix-fs.h"

#include <dirent.h>
#include <errno.h>
#include <sys/stat.h>
#include <string.h>

namespace {

static const char *TAG = "scummvm-fs";

class ReadOnlyPOSIXFilesystemNode : public POSIXFilesystemNode {
public:
	explicit ReadOnlyPOSIXFilesystemNode(const Common::String &path) : POSIXFilesystemNode(path) {}

	Common::SeekableWriteStream *createWriteStream(bool atomic) override {
		(void)atomic;
		return nullptr;
	}

	bool createDirectory() override {
		return false;
	}

	bool exists() const override {
		Common::String path = getPath();
		struct stat info;
		errno = 0;
		int result = stat(path.c_str(), &info);
		if (strcmp(path.c_str(), "/sdcard/games") == 0) {
			ESP_LOGI(TAG, "game root exists check: stat=%d errno=%d directory=%d",
			         result, errno, result == 0 && S_ISDIR(info.st_mode));
		}
		return result == 0;
	}

	bool isReadable() const override {
		struct stat info;
		return stat(getPath().c_str(), &info) == 0;
	}

	bool isWritable() const override {
		return false;
	}

	bool getChildren(AbstractFSList &list, ListMode mode, bool hidden) const override {
		Common::String path = getPath();
		DIR *directory = opendir(path.c_str());
		if (!directory) {
			return false;
		}
		struct dirent *entry;
		while ((entry = readdir(directory)) != nullptr) {
			if (entry->d_name[0] == '.' &&
			    (!hidden || entry->d_name[1] == '\0' ||
			     (entry->d_name[1] == '.' && entry->d_name[2] == '\0'))) {
				continue;
			}
			Common::String childPath = path;
			if (childPath.empty() || childPath.lastChar() != '/') {
				childPath += '/';
			}
			childPath += entry->d_name;
			struct stat info;
			if (stat(childPath.c_str(), &info) != 0) {
				continue;
			}
			const bool isDirectory = S_ISDIR(info.st_mode);
			if ((mode == Common::FSNode::kListFilesOnly && isDirectory) ||
			    (mode == Common::FSNode::kListDirectoriesOnly && !isDirectory)) {
				continue;
			}
			list.push_back(new ReadOnlyPOSIXFilesystemNode(childPath));
		}
		closedir(directory);
		return true;
	}
};

} // namespace

AbstractFSNode *POSIXESPFilesystemFactory::makeRootFileNode() const {
	return new ReadOnlyPOSIXFilesystemNode("/sdcard/");
}

AbstractFSNode *POSIXESPFilesystemFactory::makeCurrentDirectoryFileNode() const {
	return new ReadOnlyPOSIXFilesystemNode("/sdcard/");
}

AbstractFSNode *POSIXESPFilesystemFactory::makeFileNodePath(const Common::String &path) const {
	assert(!path.empty());
	Common::String normalized = Common::normalizePath(path, '/');
	if (normalized == "/scummvm-data" || normalized.hasPrefix("/scummvm-data/")) {
		return new POSIXFilesystemNode(normalized);
	}
	return new ReadOnlyPOSIXFilesystemNode(normalized);
}
