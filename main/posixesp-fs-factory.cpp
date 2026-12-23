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

#include "esp_attr.h"
#include "esp_log.h"
#include "esp_memory_utils.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"

#include "posixesp-fs-factory.h"
#include "backends/fs/abstract-fs.h"
#include "backends/fs/posix/posix-fs.h"
#include "common/stream.h"
#include "common/md5.h"
#include "memory_diagnostics.h"
#include "save_storage.h"

namespace {

static const char *TAG = "scummvm-fs";
static constexpr uint32 kReadBufferSize = 4096;
alignas(4) static DRAM_ATTR uint8_t readBuffer[kReadBufferSize];
static StaticSemaphore_t readBufferLockStorage;
static SemaphoreHandle_t readBufferLock;
static Common::String watchedSaveDirectory;
static posixesp_save_committed_fn saveCommitted;

static bool isWatchedSave(const Common::String &path) {
	if (watchedSaveDirectory.empty() || !path.hasPrefix(watchedSaveDirectory) ||
	    path.size() <= watchedSaveDirectory.size() + 1 ||
	    path[watchedSaveDirectory.size()] != '/')
		return false;
	return strchr(path.c_str() + watchedSaveDirectory.size() + 1, '/') == nullptr;
}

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
		if (!readBufferLock || xSemaphoreTake(readBufferLock, portMAX_DELAY) != pdTRUE) {
			_error = true;
			ESP_LOGE(TAG, "read buffer lock unavailable");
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
				int error = errno;
				ESP_LOGE(TAG, "read failed at offset=%lld errno=%d dst_internal=%d scratch_internal=%d",
				         (long long)::lseek(_fd, 0, SEEK_CUR), error,
				         esp_ptr_internal(data), esp_ptr_internal(readBuffer));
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
		_bytesSinceYield += total;
		if (_bytesSinceYield >= 64 * 1024) {
			_bytesSinceYield = 0;
			vTaskDelay(1);
		}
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
	uint32 _bytesSinceYield = 0;
};

class FileWriteStream final : public Common::SeekableWriteStream {
public:
	FileWriteStream(int fd, const Common::String &path, bool atomic, bool watched)
		: _fd(fd), _path(path), _atomic(atomic), _watched(watched) {}
	~FileWriteStream() override {
		if (_fd >= 0) finalize();
	}
	bool err() const override { return _error; }
	void clearErr() override { _error = false; }
	uint32 write(const void *data, uint32 size) override {
		uint32 total = 0;
		while (total < size) {
			ssize_t n = ::write(_fd, static_cast<const uint8_t *>(data) + total, size - total);
			if (n < 0 && errno == EINTR) continue;
			if (n <= 0) {
				ESP_LOGE(TAG, "write failed path=%s errno=%d src_internal=%d",
				         _path.c_str(), errno, esp_ptr_internal(data));
				_error = true;
				break;
			}
			total += static_cast<uint32>(n);
		}
		return total;
	}
	bool flush() override {
		if (_fd < 0 || ::fsync(_fd) != 0) {
			ESP_LOGE(TAG, "flush failed path=%s errno=%d", _path.c_str(), errno);
			_error = true;
			return false;
		}
		return true;
	}
	void finalize() override {
		if (_fd < 0) return;
		flush();
		if (::close(_fd) != 0) {
			ESP_LOGE(TAG, "close failed path=%s errno=%d", _path.c_str(), errno);
			_error = true;
		}
		_fd = -1;
		if (_atomic && !_error) {
			Common::String temp = _path + ".tmp";
			// FAT cannot rename over a file; save_storage_commit() keeps
			// the previous save as "<file>.bak" (#83).
			const bool card = save_storage_on_card(_path.c_str());
			if ((card ? save_storage_commit(_path.c_str())
			          : ::rename(temp.c_str(), _path.c_str())) != 0) {
				ESP_LOGE(TAG, "commit failed path=%s errno=%d", _path.c_str(), errno);
				_error = true;
			}
		}
		if (_atomic && _error)
			::unlink((_path + ".tmp").c_str());
		if (_watched && !_error && saveCommitted)
			saveCommitted(_path);
	}
	int64 pos() const override {
		off_t result = ::lseek(_fd, 0, SEEK_CUR);
		if (result < 0) _error = true;
		return result;
	}
	int64 size() const override {
		struct stat info;
		if (::fstat(_fd, &info) != 0) {
			_error = true;
			return -1;
		}
		return info.st_size;
	}
	bool seek(int64 offset, int whence = SEEK_SET) override {
		off_t value = static_cast<off_t>(offset);
		if (static_cast<int64>(value) != offset || ::lseek(_fd, value, whence) < 0) {
			_error = true;
			return false;
		}
		return true;
	}
private:
	int _fd;
	Common::String _path;
	bool _atomic;
	bool _watched;
	mutable bool _error = false;
};

class ESPPOSIXFilesystemNode : public POSIXFilesystemNode {
public:
	ESPPOSIXFilesystemNode(const Common::String &path, bool readOnly)
		: POSIXFilesystemNode(path), _readOnly(readOnly) {}

	Common::SeekableReadStream *createReadStream() override {
		Common::String path = getPath();
		static bool kyraDiagnosticDone = false;
		const bool kyraFile = path.hasSuffixIgnoreCase("/kyra.dat");
		const bool kyra = !kyraDiagnosticDone && kyraFile;
		const bool pak = path.hasSuffixIgnoreCase("/EOBDATA3.PAK");
		if (kyraFile) vTaskDelay(1);
		if (kyra) memory_checkpoint("kyra-before-open");
		if (pak) memory_checkpoint("eobpak-before-open");
		int fd = ::open(path.c_str(), O_RDONLY);
		if (fd < 0) {
			ESP_LOGE(TAG, "open read failed path=%s errno=%d", path.c_str(), errno);
			return nullptr;
		}
		struct stat info;
		if (::fstat(fd, &info) != 0 || !S_ISREG(info.st_mode)) {
			::close(fd);
			return nullptr;
		}
		ReadOnlyFileStream *stream = new ReadOnlyFileStream(fd, static_cast<int64>(info.st_size));
		if (pak) memory_checkpoint("eobpak-after-open");
		if (kyra) {
			kyraDiagnosticDone = true;
			memory_checkpoint("kyra-after-open");
			uint8 expected[16], actual[16];
			bool valid = info.st_size >= 16 && stream->seek(info.st_size - 16) &&
			             stream->read(expected, sizeof(expected)) == sizeof(expected) &&
			             stream->seek(0) &&
			             Common::computeStreamMD5(*stream, actual, info.st_size - 16) &&
			             memcmp(expected, actual, sizeof(actual)) == 0;
			ESP_LOGI(TAG, "kyra.dat checksum %s", valid ? "PASS" : "FAIL");
			memory_checkpoint("kyra-after-checksum");
			if (!stream->seek(0)) ESP_LOGE(TAG, "kyra.dat rewind failed");
		}
		return stream;
	}

	Common::SeekableWriteStream *createWriteStream(bool atomic) override {
		if (_readOnly) return nullptr;
		Common::String path = getPath();
		// ScummVM's save manager writes in place; a power cut mid-write must
		// not destroy the previous save (#68, #83).
		const bool watched = isWatchedSave(path);
		atomic = atomic || watched || save_storage_on_card(path.c_str());
		Common::String output = atomic ? path + ".tmp" : path;
		int fd = ::open(output.c_str(), O_WRONLY | O_CREAT | O_TRUNC, 0666);
		if (fd < 0) {
			ESP_LOGE(TAG, "open write failed path=%s errno=%d", output.c_str(), errno);
			return nullptr;
		}
		return new FileWriteStream(fd, path, atomic, watched);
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
		struct stat info;
		return !_readOnly && stat(getPath().c_str(), &info) == 0;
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
			list.push_back(makeNode(childPath));
		}
		closedir(directory);
		return true;
	}

protected:
	// Upstream getChild()/getParent() would create plain POSIX nodes that
	// bypass this policy and the safe save writes.
	AbstractFSNode *makeNode(const Common::String &path) const override {
		return new ESPPOSIXFilesystemNode(path, !save_storage_write_allowed(path.c_str()));
	}

private:
	bool _readOnly;
};

} // namespace

void posixesp_watch_saves(const Common::String &directory, posixesp_save_committed_fn committed) {
	Common::String normalized = directory.empty() ? directory : Common::normalizePath(directory, '/');
	while (normalized.size() > 1 && normalized.lastChar() == '/')
		normalized.deleteLastChar();
	watchedSaveDirectory = normalized;
	saveCommitted = committed;
}

POSIXESPFilesystemFactory::POSIXESPFilesystemFactory()
{
	if (!readBufferLock) {
		readBufferLock = xSemaphoreCreateMutexStatic(&readBufferLockStorage);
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
	// Writable: internal /scummvm-data and the card's beholder folder (#83).
	return new ESPPOSIXFilesystemNode(normalized, !save_storage_write_allowed(normalized.c_str()));
}
