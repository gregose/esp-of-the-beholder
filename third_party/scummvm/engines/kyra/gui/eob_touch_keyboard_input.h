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
 * Decides what GUI_EoB::checkClickableCharactersSelection() returns while
 * the touch keyboard is shown. It is header-only and free of engine types,
 * so the interaction with the stock getTextInput loop is host-unit-testable
 * (test/common/touch_keyboard.h models that loop).
 */

#ifndef KYRA_EOB_TOUCH_KEYBOARD_INPUT_H
#define KYRA_EOB_TOUCH_KEYBOARD_INPUT_H

#include "common/events.h"
#include "common/touch_keyboard.h"

namespace Kyra {
namespace EoBTouchKeyboard {

// Keys whose effect stock getTextInput applies through _keyPressed.keycode.
inline bool isEditingKey(Common::KeyCode code) {
	return code == Common::KEYCODE_BACKSPACE || code == Common::KEYCODE_LEFT || code == Common::KEYCODE_KP4
		|| code == Common::KEYCODE_RIGHT || code == Common::KEYCODE_KP6;
}

inline bool isEditingInput(const Common::KeyState &key) {
	return isEditingKey(key.keycode) || (key.ascii >= 32 && key.ascii < 126);
}

inline void consumeFrontKeyDown(const Common::Event &event, Common::KeyState &keyPressed, int &input) {
	if (event.type != Common::EVENT_KEYDOWN)
		return;
	keyPressed = event.kbd;
	input = keyPressed.ascii;
	if (!input && isEditingKey(keyPressed.keycode))
		input = 1;
}

/**
 * Returns the value the hook hands to the stock inner loop and updates the
 * GUI's _keyPressed for it. At most one touch action is emitted per call.
 *
 * frontKeyDown:       the front event is a KEYDOWN, which the stock loop
 *                     consumes in this pass. Touch actions wait only for
 *                     that key; KEYDOWNs further back are later input, so
 *                     deferring for them would reorder earlier touches.
 * editKeyDownPending: a queued KEYDOWN edits text or moves the caret; it
 *                     cancels a pending field-tap caret target.
 * keyPressed:         the GUI's _keyPressed, possibly still holding an
 *                     ASCII-zero editing key from the previous scan (stock
 *                     leaves `in` at 0 for those, so the inner loop would
 *                     otherwise keep spinning and a later action would
 *                     overwrite or misapply it).
 */
inline uint16 arbitrateTouchInput(Common::TouchKeyboard::Core &core, bool frontKeyDown, bool editKeyDownPending, Common::KeyState &keyPressed) {
	using namespace Common::TouchKeyboard;

	if (editKeyDownPending)
		core.cancelCursorRequest();

	if (keyPressed.ascii == 0 && isEditingKey(keyPressed.keycode)) {
		core.cancelCursorRequest();
		return 1;
	}

	if (frontKeyDown)
		return 0;

	Common::TouchKeyboard::Action a;
	if (!core.popAction(a))
		return 0;

	keyPressed.reset();
	switch (a.type) {
	case kActChar: {
		uint8 c = (uint8)a.ch;
		if (c >= 'a' && c <= 'z')
			c -= 32;
		return (c >= 32 && c <= 125) ? c : 0;
	}
	case kActBackspace:
		keyPressed.keycode = Common::KEYCODE_BACKSPACE;
		return 8;
	case kActLeft:
		keyPressed.keycode = Common::KEYCODE_LEFT;
		return 1;
	case kActRight:
		keyPressed.keycode = Common::KEYCODE_RIGHT;
		return 1;
	case kActDone:
		keyPressed.keycode = Common::KEYCODE_RETURN;
		return 13;
	case kActCancel:
		keyPressed.keycode = Common::KEYCODE_ESCAPE;
		return 27;
	default:
		return 0;
	}
}

} // End of namespace EoBTouchKeyboard
} // End of namespace Kyra

#endif
