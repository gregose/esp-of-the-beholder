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
 * Engine-independent on-screen keyboard core: layout description, full-pitch
 * hit-testing, commit-on-release with slide tracking, key repeat, paging and
 * a queue of committed actions. It has no drawing, engine types or OSystem
 * calls: callers pass pointer positions and the current time, so the whole
 * core is host-unit-testable. Each engine supplies its own native renderer.
 */

#ifndef COMMON_TOUCH_KEYBOARD_H
#define COMMON_TOUCH_KEYBOARD_H

#include "common/rect.h"
#include "common/scummsys.h"

namespace Common {
namespace TouchKeyboard {

enum ActionType {
	kActNone = 0,
	kActChar,       // insert KeyDef::ch
	kActBackspace,
	kActLeft,       // produced by field taps (cursor moves)
	kActRight,
	kActDone,       // engine maps to its "accept" key
	kActCancel,     // engine maps to its "cancel" key
	kActPage        // handled inside the core: switch to KeyDef::targetPage
};

enum KeyFlags {
	kKeyRepeats = 1 << 0   // fires at repeatDelayMs while held, then every repeatIntervalMs
};

struct KeyDef {
	const char *label;     // drawn by the engine's renderer, never by the core
	int16 x, y, w, h;      // key box in the layout's coordinate space
	ActionType action;
	char ch;               // for kActChar
	uint8 flags;           // KeyFlags
	uint8 targetPage;      // for kActPage
};

struct PageDef {
	const KeyDef *keys;
	uint16 numKeys;
};

struct LayoutDef {
	Rect panel;              // everything inside is owned by the keyboard
	Rect field;              // echo field; taps above field.bottom move the cursor
	int16 fieldTextX;        // x of character 0 in the field
	int16 fieldCharAdvance;  // fixed advance per character
	const PageDef *pages;
	uint8 numPages;
	uint16 repeatDelayMs;
	uint16 repeatIntervalMs;
};

struct Action {
	ActionType type;
	char ch;
};

class Core {
public:
	enum {
		kMaxPages = 4,
		kMaxKeys = 64,
		kMaxRows = 8,
		kQueueSize = 64
	};

	enum { kHitNone = -1, kHitField = -2 };

	Core();

	// Starts a session on page 0 with no key pressed, every key enabled,
	// an empty queue and no caret target.
	void begin(const LayoutDef *layout, uint32 nowMs);
	void end();
	bool isActive() const { return _layout != nullptr; }

	// A disabled key is not drawn by the renderer and its hit cell is inert.
	void setKeyEnabled(uint8 page, uint16 key, bool enabled);
	bool isKeyEnabled(uint8 page, uint16 key) const;

	// Pointer input, in layout coordinates. Down inside the panel captures the
	// pointer until up; down outside the panel is ignored, and so is its up.
	void pointerDown(const Point &p, uint32 nowMs);
	void pointerMove(const Point &p, uint32 nowMs);
	void pointerUp(const Point &p, uint32 nowMs);
	bool isCaptured() const { return _captured; }

	// Drives key repeat. Call every loop iteration.
	void update(uint32 nowMs);

	// Engine cursor state, refreshed once per completed text-input iteration.
	// Caret steps are generated only from a state refreshed after the last step.
	void setCursor(int pos, int len, int maxLen);
	// Replaces any pending absolute caret target.
	void requestCursorPosition(int target);
	// Cancels a pending caret target (explicit edit or navigation key).
	void cancelCursorRequest();
	bool hasCursorRequest() const { return _caretTarget >= 0; }
	// Character index a field tap at x selects, clamped to the current text.
	int fieldTapTarget(int16 x) const;

	// Committed key actions, oldest first. When the queue is empty, popAction
	// may instead return one Left/Right step toward the caret target.
	bool hasAction() const;
	bool popAction(Action &out);

	// Full-pitch hit test on the current page: a key index, kHitField or
	// kHitNone. Rows own the bands between the midpoints of neighbouring row
	// gaps (the first starts at field.bottom, the last ends at panel.bottom);
	// within a row the horizontally nearest key wins. Disabled keys keep
	// their cell but resolve to kHitNone.
	int hitTest(const Point &p) const;

	// Renderer state.
	const LayoutDef *layout() const { return _layout; }
	uint8 page() const { return _page; }
	const PageDef &currentPage() const { return _layout->pages[_page]; }
	int pressedKey() const { return _pressedKey; }
	bool takePageDirty();
	bool takeKeyDirty(int &key);

private:
	void setPressed(int key, uint32 nowMs);
	void commitKey(int key);
	bool pushAction(ActionType type, char ch);
	void markKeyDirty(int key);
	bool stepTowardCaret(Action &out) const;
	int caretLimit() const;

	const LayoutDef *_layout;
	uint8 _page;
	uint64 _disabled[kMaxPages];
	uint64 _keyDirty;
	bool _pageDirty;

	bool _captured;
	int _pressedKey;
	uint32 _nextRepeatMs;
	bool _repeatFired;

	Action _queue[kQueueSize];
	uint _queueHead;
	uint _queueCount;

	int _cursorPos;
	int _cursorLen;
	int _cursorMaxLen;
	bool _cursorFresh;
	int _caretTarget;
};

} // End of namespace TouchKeyboard
} // End of namespace Common

#endif
