/* ScummVM - Graphic Adventure Engine
 *
 * This program is free software: you can redistribute it and/or modify
 * it under the terms of the GNU General Public License as published by
 * the Free Software Foundation, either version 3 of the License, or
 * (at your option) any later version.
 */

#ifndef POSIXESP_FILESYSTEM_FACTORY_H
#define POSIXESP_FILESYSTEM_FACTORY_H

#include "backends/fs/fs-factory.h"
#include "common/str.h"

typedef void (*posixesp_save_committed_fn)(const Common::String &path);

// Files written directly in `directory` are always written atomically
// (<file>.tmp, then rename) and reported to `committed` once the rename
// succeeds. An empty directory turns watching off.
void posixesp_watch_saves(const Common::String &directory, posixesp_save_committed_fn committed);

class POSIXESPFilesystemFactory : public FilesystemFactory {
public:
	POSIXESPFilesystemFactory();

protected:
	AbstractFSNode *makeRootFileNode() const override;
	AbstractFSNode *makeCurrentDirectoryFileNode() const override;
	AbstractFSNode *makeFileNodePath(const Common::String &path) const override;
};

#endif
