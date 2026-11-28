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

// Downstream addition (ESP of the Beholder, issue #9). See touch_keyboard.h.

#include "common/touch_keyboard.h"
#include "common/textconsole.h"

namespace Common {
namespace TouchKeyboard {

namespace {

bool timeReached(uint32 nowMs, uint32 deadlineMs) {
	return (int32)(nowMs - deadlineMs) >= 0;
}

int horizontalDistance(const KeyDef &k, int16 x) {
	if (x < k.x)
		return k.x - x;
	if (x >= k.x + k.w)
		return x - (k.x + k.w) + 1;
	return 0;
}

} // End of anonymous namespace

Core::Core() : _layout(nullptr) {
	begin(nullptr, 0);
}

void Core::begin(const LayoutDef *layout, uint32 nowMs) {
	if (layout) {
		assert(layout->numPages > 0 && layout->numPages <= kMaxPages);
		for (uint8 i = 0; i < layout->numPages; ++i)
			assert(layout->pages[i].numKeys <= kMaxKeys);
		assert(!layout->collapsed || (layout->numPages < kMaxPages && layout->collapsed->numKeys <= kMaxKeys));
	}

	_layout = layout;
	_page = 0;
	for (int i = 0; i < kMaxPages; ++i)
		_disabled[i] = 0;
	_keyDirty = 0;
	_pageDirty = layout != nullptr;
	_hidden = false;
	_downInReopen = false;
	_reopenArea = Rect();
	_captured = false;
	_pressedKey = -1;
	_nextRepeatMs = nowMs;
	_repeatFired = false;
	_queueHead = 0;
	_queueCount = 0;
	_cursorPos = 0;
	_cursorLen = 0;
	_cursorMaxLen = 0;
	_cursorFresh = false;
	_caretTarget = -1;
}

void Core::end() {
	begin(nullptr, 0);
}

bool Core::hasPage(uint8 page) const {
	return _layout && (page < _layout->numPages || (page == kCollapsedPage && _layout->collapsed));
}

void Core::setKeyEnabled(uint8 page, uint16 key, bool enabled) {
	if (!hasPage(page) || key >= pageDef(page).numKeys)
		return;

	const uint64 bit = (uint64)1 << key;
	const uint64 old = _disabled[page];
	_disabled[page] = enabled ? (old & ~bit) : (old | bit);
	if (old == _disabled[page] || page != activePage())
		return;

	if (!enabled && _pressedKey == key)
		_pressedKey = -1;
	markKeyDirty(key);
}

bool Core::isKeyEnabled(uint8 page, uint16 key) const {
	if (!hasPage(page) || key >= pageDef(page).numKeys)
		return false;
	return !(_disabled[page] & ((uint64)1 << key));
}

int Core::hitTest(const Point &p) const {
	if (!_layout)
		return kHitNone;
	if (_hidden) {
		if (_layout->collapsed) {
			for (uint16 i = 0; i < _layout->collapsed->numKeys; ++i) {
				const KeyDef &k = _layout->collapsed->keys[i];
				if (Rect(k.x, k.y, k.x + k.w, k.y + k.h).contains(p))
					return isKeyEnabled(kCollapsedPage, i) ? (int)i : (int)kHitNone;
			}
		}
		return _reopenArea.contains(p) ? (int)kHitReopen : (int)kHitNone;
	}
	if (!_layout->panel.contains(p))
		return kHitNone;
	if (p.y < _layout->field.bottom)
		return kHitField;

	const PageDef &pg = currentPage();

	// Collect the rows (distinct key tops), sorted top to bottom.
	int16 rowTop[kMaxRows], rowBottom[kMaxRows];
	int numRows = 0;
	for (uint16 i = 0; i < pg.numKeys; ++i) {
		const KeyDef &k = pg.keys[i];
		int r = 0;
		while (r < numRows && rowTop[r] != k.y)
			++r;
		if (r < numRows) {
			rowBottom[r] = MAX<int16>(rowBottom[r], k.y + k.h);
			continue;
		}
		if (numRows == kMaxRows)
			continue;
		int ins = numRows++;
		while (ins > 0 && rowTop[ins - 1] > k.y) {
			rowTop[ins] = rowTop[ins - 1];
			rowBottom[ins] = rowBottom[ins - 1];
			--ins;
		}
		rowTop[ins] = k.y;
		rowBottom[ins] = k.y + k.h;
	}

	int row = -1;
	for (int r = 0; r < numRows; ++r) {
		const int bandEnd = (r == numRows - 1) ? _layout->panel.bottom : (rowBottom[r] + rowTop[r + 1]) / 2;
		if (p.y < bandEnd) {
			row = r;
			break;
		}
	}
	if (row < 0)
		return kHitNone;

	int best = kHitNone;
	int bestDist = 0;
	for (uint16 i = 0; i < pg.numKeys; ++i) {
		const KeyDef &k = pg.keys[i];
		if (k.y != rowTop[row])
			continue;
		const int d = horizontalDistance(k, p.x);
		if (best == kHitNone || d < bestDist) {
			best = i;
			bestDist = d;
		}
	}

	if (best >= 0 && !isKeyEnabled(activePage(), best))
		return kHitNone;
	return best;
}

void Core::pointerDown(const Point &p, uint32 nowMs) {
	if (!_layout || _captured || (!_hidden && !_layout->panel.contains(p)))
		return;
	_captured = true;
	_downInReopen = _hidden && _reopenArea.contains(p);
	const int hit = hitTest(p);
	setPressed(hit >= 0 ? hit : -1, nowMs);
}

void Core::pointerMove(const Point &p, uint32 nowMs) {
	if (!_captured)
		return;
	const int hit = hitTest(p);
	setPressed(hit >= 0 ? hit : -1, nowMs);
}

void Core::pointerUp(const Point &p, uint32 nowMs) {
	if (!_captured)
		return;
	_captured = false;

	const int hit = hitTest(p);
	const bool repeatedHere = (hit >= 0 && hit == _pressedKey && _repeatFired);
	setPressed(-1, nowMs);

	if (hit >= 0) {
		if (!repeatedHere)
			commitKey(hit);
	} else if (hit == kHitReopen) {
		if (_downInReopen)
			setHidden(false);
	} else if (hit == kHitField) {
		requestCursorPosition(fieldTapTarget(p.x));
	}
}

void Core::update(uint32 nowMs) {
	if (!_captured || _pressedKey < 0)
		return;
	const KeyDef &k = currentPage().keys[_pressedKey];
	if (!(k.flags & kKeyRepeats) || !timeReached(nowMs, _nextRepeatMs))
		return;

	commitKey(_pressedKey);
	_repeatFired = true;
	// Schedule from now rather than the previous deadline, so a slow engine
	// loop never produces a burst of catch-up repeats.
	_nextRepeatMs = nowMs + _layout->repeatIntervalMs;
}

void Core::setHidden(bool hidden) {
	if (!_layout || hidden == _hidden)
		return;
	_hidden = hidden;
	_captured = false;
	_downInReopen = false;
	_pressedKey = -1;
	_repeatFired = false;
	_keyDirty = 0;
	_pageDirty = true;
}

void Core::setCursor(int pos, int len, int maxLen) {
	_cursorPos = pos;
	_cursorLen = len;
	_cursorMaxLen = maxLen;
	_cursorFresh = true;
	// A queued edit can still move a cursor currently at the target.
	if (_caretTarget >= 0 && _queueCount == 0 && CLIP(_caretTarget, 0, caretLimit()) == _cursorPos)
		_caretTarget = -1;
}

int Core::caretLimit() const {
	int hi = _cursorLen;
	if (_cursorMaxLen > 0)
		hi = MIN(hi, _cursorMaxLen - 1);
	return MAX(hi, 0);
}

void Core::requestCursorPosition(int target) {
	_caretTarget = MAX(target, 0);
}

void Core::cancelCursorRequest() {
	_caretTarget = -1;
}

int Core::fieldTapTarget(int16 x) const {
	if (!_layout)
		return 0;
	const int adv = MAX<int>(_layout->fieldCharAdvance, 1);
	const int rel = x - _layout->fieldTextX;
	const int target = rel <= 0 ? 0 : (rel + adv / 2) / adv;
	return CLIP(target, 0, caretLimit());
}

bool Core::stepTowardCaret(Action &out) const {
	if (_caretTarget < 0 || !_cursorFresh)
		return false;
	const int target = CLIP(_caretTarget, 0, caretLimit());
	if (target == _cursorPos)
		return false;
	out.type = target < _cursorPos ? kActLeft : kActRight;
	out.ch = 0;
	return true;
}

bool Core::hasAction() const {
	Action unused;
	return _queueCount > 0 || stepTowardCaret(unused);
}

bool Core::popAction(Action &out) {
	if (_queueCount > 0) {
		out = _queue[_queueHead];
		_queueHead = (_queueHead + 1) % kQueueSize;
		--_queueCount;
		// Any emitted action changes the engine's cursor state; the next caret
		// step must wait for the engine to report it.
		_cursorFresh = false;
		return true;
	}
	if (stepTowardCaret(out)) {
		_cursorFresh = false;
		return true;
	}
	return false;
}

bool Core::takePageDirty() {
	const bool dirty = _pageDirty;
	_pageDirty = false;
	return dirty;
}

bool Core::takeKeyDirty(int &key) {
	if (!_keyDirty)
		return false;
	for (int i = 0; i < kMaxKeys; ++i) {
		const uint64 bit = (uint64)1 << i;
		if (_keyDirty & bit) {
			_keyDirty &= ~bit;
			key = i;
			return true;
		}
	}
	return false;
}

void Core::setPressed(int key, uint32 nowMs) {
	if (key == _pressedKey)
		return;
	markKeyDirty(_pressedKey);
	markKeyDirty(key);
	_pressedKey = key;
	_repeatFired = false;
	if (key >= 0)
		_nextRepeatMs = nowMs + _layout->repeatDelayMs;
}

void Core::commitKey(int key) {
	const KeyDef &k = currentPage().keys[key];
	switch (k.action) {
	case kActPage:
		if (k.targetPage < _layout->numPages && k.targetPage != _page) {
			_page = k.targetPage;
			_pressedKey = -1;
			_keyDirty = 0;
			_pageDirty = true;
		}
		break;
	case kActChar:
	case kActBackspace:
		cancelCursorRequest();
		pushAction(k.action, k.ch);
		break;
	case kActHide:
		setHidden(true);
		break;
	case kActShow:
		setHidden(false);
		break;
	case kActNone:
		break;
	default:
		pushAction(k.action, k.ch);
		break;
	}
}

bool Core::pushAction(ActionType type, char ch) {
	if (_queueCount == kQueueSize)
		return false;
	Action &a = _queue[(_queueHead + _queueCount) % kQueueSize];
	a.type = type;
	a.ch = ch;
	++_queueCount;
	return true;
}

void Core::markKeyDirty(int key) {
	if (key >= 0 && key < kMaxKeys && !_pageDirty)
		_keyDirty |= (uint64)1 << key;
}

} // End of namespace TouchKeyboard
} // End of namespace Common
