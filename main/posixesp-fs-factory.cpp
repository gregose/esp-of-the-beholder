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

#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <sys/stat.h>
#include <string.h>
#include <unistd.h>

#include "esp_heap_caps.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"

#include "posixesp-fs-factory.h"
#include "backends/fs/abstract-fs.h"
#include "backends/fs/posix/posix-fs.h"
#include "common/stream.h"

namespace {

static const char *TAG = "scummvm-fs";
static constexpr uint32 kReadBufferSize = 4096;
static uint8_t *readBuffer;
static SemaphoreHandle_t readBufferLock;

class ReadOnlyFileStream final : public Common::SeekableReadStream {
public:
	ReadOnlyFileStream(int fd, int64 size) : _fd(fd), _size(size) {}

	~ReadOnlyFileStream() override {
		close(_fd);
	}

	bool err() const override {
		return _error;
	}

	void clearErr() override {
		_error = false;
		_eos = false;
	}

	bool eos() const override {
		return _eos;
	}

	uint32 read(void *data, uint32 size) override {
		if (!size) {
			return 0;
		}
		if (!readBuffer || !readBufferLock ||
		    xSemaphoreTake(readBufferLock, portMAX_DELAY) != pdTRUE) {
			_error = true;
			return 0;
		}
		uint32 total = 0;
		while (total < size) {
			uint32 chunk = size - total;
			if (chunk > kReadBufferSize) {
				chunk = kReadBufferSize;
			}
			ssize_t bytes_read;
			do {
				bytes_read = ::read(_fd, readBuffer, chunk);
			} while (bytes_read < 0 && errno == EINTR);
			if (bytes_read < 0) {
				_error = true;
				ESP_LOGE(TAG, "read failed at offset=%lld errno=%d",
				         (long long)::lseek(_fd, 0, SEEK_CUR), errno);
				break;
			}
			if (bytes_read == 0) {
				_eos = true;
				break;
			}
			_eos = false;
			memcpy(static_cast<uint8_t *>(data) + total, readBuffer,
			       static_cast<size_t>(bytes_read));
			total += static_cast<uint32>(bytes_read);
		}
		xSemaphoreGive(readBufferLock);
		return total;
	}

	int64 pos() const override {
		off_t position = ::lseek(_fd, 0, SEEK_CUR);
		if (position < 0) {
			_error = true;
			return -1;
		}
		return static_cast<int64>(position);
	}

	int64 size() const override {
		return _size;
	}

	bool seek(int64 offset, int whence = SEEK_SET) override {
		off_t seek_offset = static_cast<off_t>(offset);
		if (static_cast<int64>(seek_offset) != offset || ::lseek(_fd, seek_offset, whence) < 0) {
			_error = true;
			return false;
		}
		_eos = false;
		return true;
	}

private:
	int _fd;
	int64 _size;
	mutable bool _error = false;
	bool _eos = false;
};

class ESPPOSIXFilesystemNode : public POSIXFilesystemNode {
public:
	ESPPOSIXFilesystemNode(const Common::String &path, bool readOnly)
		: POSIXFilesystemNode(path), _readOnly(readOnly) {}

	Common::SeekableReadStream *createReadStream() override {
		Common::String path = getPath();
		int fd = ::open(path.c_str(), O_RDONLY);
		if (fd < 0) {
			return nullptr;
		}
		struct stat info;
		if (::fstat(fd, &info) != 0 || !S_ISREG(info.st_mode)) {
			::close(fd);
			return nullptr;
		}
		return new ReadOnlyFileStream(fd, static_cast<int64>(info.st_size));
	}

	Common::SeekableWriteStream *createWriteStream(bool atomic) override {
		return _readOnly ? nullptr : POSIXFilesystemNode::createWriteStream(atomic);
	}

	bool createDirectory() override {
		return !_readOnly && POSIXFilesystemNode::createDirectory();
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
		return !_readOnly && POSIXFilesystemNode::isWritable();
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
			list.push_back(new ESPPOSIXFilesystemNode(childPath, _readOnly));
		}
		closedir(directory);
		return true;
	}

private:
	bool _readOnly;
};

} // namespace

POSIXESPFilesystemFactory::POSIXESPFilesystemFactory()
{
	if (!readBuffer) {
		readBuffer = static_cast<uint8_t *>(
			heap_caps_malloc(kReadBufferSize, MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT));
		if (!readBuffer) {
			ESP_LOGE(TAG, "cannot allocate shared internal read buffer");
		}
	}
	if (!readBufferLock) {
		readBufferLock = xSemaphoreCreateMutex();
		if (!readBufferLock) {
			ESP_LOGE(TAG, "cannot create internal file-read mutex");
		}
	}
}

AbstractFSNode *POSIXESPFilesystemFactory::makeRootFileNode() const {
	return new ESPPOSIXFilesystemNode("/sdcard/", true);
}

AbstractFSNode *POSIXESPFilesystemFactory::makeCurrentDirectoryFileNode() const {
	return new ESPPOSIXFilesystemNode("/sdcard/", true);
}

AbstractFSNode *POSIXESPFilesystemFactory::makeFileNodePath(const Common::String &path) const {
	assert(!path.empty());
	Common::String normalized = Common::normalizePath(path, '/');
	const bool readOnly = normalized != "/scummvm-data" &&
	                      !normalized.hasPrefix("/scummvm-data/");
	return new ESPPOSIXFilesystemNode(normalized, readOnly);
}
