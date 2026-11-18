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

class POSIXESPFilesystemFactory : public FilesystemFactory {
public:
	POSIXESPFilesystemFactory();

protected:
	AbstractFSNode *makeRootFileNode() const override;
	AbstractFSNode *makeCurrentDirectoryFileNode() const override;
	AbstractFSNode *makeFileNodePath(const Common::String &path) const override;
};

#endif
