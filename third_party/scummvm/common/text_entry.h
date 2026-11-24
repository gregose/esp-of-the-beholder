/* ScummVM - Graphic Adventure Engine
 *
 * ScummVM is the legal property of its developers, whose names
 * are too numerous to list here. Please refer to the COPYRIGHT
 * file distributed with this source distribution.
 *
 * This program is free software: you can redistribute it and/or modify
 * it under the terms of the GNU General Public License as published by
 * the Free Software Foundation, either version 3 of the License, or
 * (at your option) any later version.
 *
 * This program is distributed in the hope that it will be useful,
 * but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
 * GNU General Public License for more details.
 *
 * You should have received a copy of the GNU General Public License
 * along with this program.  If not, see <http://www.gnu.org/licenses/>.
 *
 */

/*
 * Downstream addition (ESP of the Beholder, issue #9).
 *
 * Generic text-entry signal. An engine wraps each text-entry prompt in a
 * TextEntryScope; a backend that registered a callback is told when text
 * entry starts and ends, so it can switch its touch input mode. The callback
 * runs on the engine thread; hand state to other tasks safely.
 */

#ifndef COMMON_TEXT_ENTRY_H
#define COMMON_TEXT_ENTRY_H

#include "common/rect.h"

namespace Common {

struct TextEntryInfo {
	Rect keyboardRect;    // game-screen area covered by an engine-drawn keyboard; empty if none
	bool engineKeyboard;  // the engine draws its own keyboard; the backend must not show one
};

typedef void (*TextEntryCallback)(bool active, const TextEntryInfo *info, void *userData);

// Registers the backend listener (nullptr removes it). Call once, at startup.
void setTextEntryCallback(TextEntryCallback cb, void *userData);

// True while at least one TextEntryScope is alive.
bool isTextEntryActive();

// Begin fires when the nesting depth goes from 0 to 1, end when it returns
// to 0. With no listener registered the scope only tracks the depth.
class TextEntryScope {
public:
	explicit TextEntryScope(const TextEntryInfo &info);
	~TextEntryScope();

private:
	TextEntryScope(const TextEntryScope &);
	TextEntryScope &operator=(const TextEntryScope &);
};

} // End of namespace Common

#endif
