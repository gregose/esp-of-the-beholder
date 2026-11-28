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
 * Downstream addition (ESP of the Beholder, issues #9 and #59).
 *
 * Native EOB renderer for the touch keyboard. GUI_EoB::getTextInput() is
 * left as stock as possible: on entry the panel is drawn over the bottom of
 * the screen and the field coordinates are redirected into the panel's echo
 * field, so stock code draws the text, cursor and blink there with the
 * caller's own font and colours. Keys are drawn with drawMenuButtonBox() and
 * _menuFont, as the game draws its own menu buttons. On exit the screen
 * under the panel is restored and stock's last field draw is replayed at the
 * caller's coordinates.
 *
 * HIDE collapses the panel without ending the prompt: the caller's screen is
 * restored, stock's field moves back to the caller's coordinates with the
 * current draft and caret, and only CANCEL, KEYBOARD and a tap on that field
 * stay touchable. Reopening redraws the panel with the same draft and page.
 */

#ifdef ENABLE_EOB

#include "kyra/engine/eobcommon.h"
#include "kyra/gui/gui_eob.h"
#include "kyra/gui/eob_touch_keyboard_input.h"
#include "kyra/gui/eob_touch_keyboard_layout.h"

#include "common/config-manager.h"
#include "common/system.h"
#include "common/text_entry.h"
#include "common/util.h"

namespace Kyra {

struct EoBTouchKeyboardState {
	EoBTouchKeyboardState(const Common::TextEntryInfo &info, uint8 *buffer, int x, int y, int fieldW, int fieldH)
		: scope(info), underlay(buffer), fieldBackground(buffer + EoBTouchKeyboard::kPanelW * EoBTouchKeyboard::kPanelH),
		  nativeX(x), nativeY(y), fieldBackgroundW(fieldW), fieldBackgroundH(fieldH), collapsed(false) {}
	~EoBTouchKeyboardState() { free(underlay); }

	Common::TextEntryScope scope;
	Common::TouchKeyboard::Core core;
	uint8 *underlay;           // the caller's screen under the panel
	uint8 *fieldBackground;    // the caller's field before any draw, as stock backs it up
	int nativeX;
	int nativeY;
	int fieldBackgroundW;
	int fieldBackgroundH;
	bool collapsed;            // what is on screen; the core's state may be ahead
};

namespace {

// Like ConfMan::getBool() (including registered defaults), but a missing,
// empty or malformed value reads as unset instead of calling error().
bool readConfigBool(const char *key, bool &value) {
	const Common::String &s = ConfMan.get(key);
	return !s.empty() && Common::parseBool(s, value);
}

} // End of anonymous namespace

bool GUI_EoB::touchKeyboardWanted() const {
	if (_vm->_flags.platform != Common::kPlatformDOS || _vm->_flags.lang == Common::ZH_TWN)
		return false;

	bool value = false;
	if (readConfigBool("eob_touch_keyboard", value))
		return value;

	return g_system->hasFeature(OSystem::kFeatureTouchscreen) && readConfigBool("eob_touch_controls", value) && value;
}

bool GUI_EoB::touchKeyboardBegin(int &x, int &y, int destMaxLen) {
	using namespace EoBTouchKeyboard;

	if (_touchKb || !touchKeyboardWanted())
		return false;

	// The region stock backs up to page 2 for its field.
	const int fieldX = (x - 1) << 3;
	const int fieldW = (destMaxLen + 2) << 3;
	const int fieldH = _textInputHeight;

	// DOS EOB uses 8-bit screen pages.
	const int bytes = kPanelW * kPanelH + fieldW * fieldH;
	uint8 *buffer = (uint8 *)malloc(bytes);
	if (!buffer) {
		warning("EOB touch keyboard: cannot allocate %d byte underlay, using stock text input", bytes);
		return false;
	}
	_screen->copyRegionToBuffer(0, kPanelX, kPanelY, kPanelW, kPanelH, buffer);

	Common::TextEntryInfo info;
	info.keyboardRect = kLayout.panel;
	info.engineKeyboard = true;
	_touchKb = new EoBTouchKeyboardState(info, buffer, x, y, fieldW, fieldH);
	_screen->copyRegionToBuffer(0, fieldX, y, fieldW, fieldH, _touchKb->fieldBackground);

	Common::TouchKeyboard::Core &core = _touchKb->core;
	beginSession(core, &kLayout, _vm->_system->getMillis(), _textInputContext, kCancelKeyIndex, kCollapsedCancelIndex);
	Common::Rect reopen(fieldX, y, fieldX + fieldW, y + fieldH);
	reopen.grow(kReopenMargin);
	reopen.clip(Common::Rect(0, 0, 320, 200));
	core.setReopenArea(reopen);

	_touchKb->collapsed = core.isHidden();
	if (_touchKb->collapsed)
		return true;

	touchKeyboardDrawPanel();
	x = kFieldTextCol;
	y = kFieldTextY;
	return true;
}

void GUI_EoB::touchKeyboardDrawPanel() {
	using namespace EoBTouchKeyboard;
	const uint8 frame1 = _vm->guiSettings()->colors.frame1;
	const uint8 frame2 = _vm->guiSettings()->colors.frame2;
	drawMenuButtonBox(kPanelX, kPanelY, kPanelW, kPanelH, false, false);
	_vm->gui_drawBox(kFieldX, kFieldY, kFieldW, kFieldH, frame2, frame1, -1);
	_vm->gui_drawBox(kFieldX + 1, kFieldY + 1, kFieldW - 2, kFieldH - 2, frame2, frame1, -1);
}

void GUI_EoB::touchKeyboardRestoreScreen() {
	using namespace EoBTouchKeyboard;
	const EoBTouchKeyboardState *state = _touchKb;
	_screen->copyBlockToPage(0, kPanelX, kPanelY, kPanelW, kPanelH, state->underlay);
	// The caller's field can lie above the panel (save slot 0), where the
	// underlay does not reach; it may hold a draft drawn while collapsed.
	_screen->copyBlockToPage(0, (state->nativeX - 1) << 3, state->nativeY, state->fieldBackgroundW, state->fieldBackgroundH, state->fieldBackground);
}

// Redraws stock's field at x/y exactly as stock's last iteration would leave
// it, including its page-2 backup of the field background.
void GUI_EoB::touchKeyboardDrawField(int x, int y, const char *dest, int destMaxLen, int pos, int textColor1, int textColor2, int cursorColor, uint8 cursorState, const char *sufx) {
	const uint8 black = _vm->guiSettings()->colors.guiColorBlack;
	_screen->copyRegion((x - 1) << 3, y, 0, 200 - _textInputHeight, (destMaxLen + 2) << 3, _textInputHeight, 0, 2, Screen::CR_NO_P_CHECK);
	_screen->printShadedText(dest, x << 3, y, textColor1, textColor2, black);
	if (cursorState)
		_screen->printText(sufx, (x + pos) << 3, y, textColor1, cursorColor);
	else
		_screen->printShadedText(sufx, (x + pos) << 3, y, textColor1, textColor2, black);
}

void GUI_EoB::touchKeyboardSyncVisibility(int &x, int &y, const char *dest, int destMaxLen, int pos, int textColor1, int textColor2, int cursorColor, uint8 cursorState, const char *sufx) {
	using namespace EoBTouchKeyboard;

	EoBTouchKeyboardState *state = _touchKb;
	if (state->collapsed == state->core.isHidden())
		return;
	state->collapsed = state->core.isHidden();

	touchKeyboardRestoreScreen();
	if (state->collapsed) {
		x = state->nativeX;
		y = state->nativeY;
	} else {
		touchKeyboardDrawPanel();
		x = kFieldTextCol;
		y = kFieldTextY;
	}
	touchKeyboardDrawField(x, y, dest, destMaxLen, pos, textColor1, textColor2, cursorColor, cursorState, sufx);
	touchKeyboardRedraw();
	_screen->updateScreen();
}

void GUI_EoB::touchKeyboardSetCursor(int pos, int len, int maxLen) {
	if (_touchKb)
		_touchKb->core.setCursor(pos, len, maxLen);
}

void GUI_EoB::touchKeyboardEnd(const char *dest, int destMaxLen, int pos, int textColor1, int textColor2, int cursorColor, uint8 cursorState, const char *sufx) {
	EoBTouchKeyboardState *state = _touchKb;
	state->core.end();

	// Leave page 2 and the native field exactly as stock's last iteration would.
	touchKeyboardRestoreScreen();
	touchKeyboardDrawField(state->nativeX, state->nativeY, dest, destMaxLen, pos, textColor1, textColor2, cursorColor, cursorState, sufx);
	_screen->updateScreen();

	// Ends the TextEntryScope, on every exit path including shouldQuit().
	_touchKb = nullptr;
	delete state;
}

void GUI_EoB::touchKeyboardDrawKey(int index, bool pressed) {
	const Common::TouchKeyboard::KeyDef &k = _touchKb->core.currentPage().keys[index];
	drawMenuButtonBox(k.x, k.y, k.w, k.h, pressed, false);

	const int lx = k.x + ((k.w - _screen->getTextWidth(k.label)) >> 1) + 1;
	const int ly = k.y + EoBTouchKeyboard::kLabelYOffs;
	if (pressed) {
		_screen->printText(k.label, lx, ly, _vm->guiSettings()->colors.guiColorLightRed, 0);
	} else {
		const int col = (_vm->_configRenderMode == Common::kRenderCGA) ? 1 : _vm->guiSettings()->colors.guiColorWhite;
		_screen->printShadedText(k.label, lx, ly, col, 0, _vm->guiSettings()->colors.guiColorBlack);
	}
}

void GUI_EoB::touchKeyboardRedraw() {
	Common::TouchKeyboard::Core &core = _touchKb->core;
	// A visibility change is drawn by touchKeyboardSyncVisibility(), which
	// needs stock's field state, and which then calls back here.
	if (_touchKb->collapsed != core.isHidden())
		return;
	const uint8 page = core.activePage();
	bool changed = false;

	// Labels use the menu font; the caller's font stays current for the echo text.
	Screen::FontId oldFont = _screen->setFont(_menuFont);

	if (core.takePageDirty()) {
		if (!core.isHidden())
			_screen->fillRect(2, EoBTouchKeyboard::kFieldY + EoBTouchKeyboard::kFieldH + 1, 317, 197, _vm->guiSettings()->colors.fill);
		const Common::TouchKeyboard::PageDef &pg = core.currentPage();
		for (int i = 0; i < pg.numKeys; ++i) {
			if (core.isKeyEnabled(page, i))
				touchKeyboardDrawKey(i, i == core.pressedKey());
		}
		changed = true;
	}

	int key;
	while (core.takeKeyDirty(key)) {
		if (core.isKeyEnabled(page, key))
			touchKeyboardDrawKey(key, key == core.pressedKey());
		changed = true;
	}

	_screen->setFont(oldFont);

	if (changed)
		_screen->updateScreen();
}

uint16 GUI_EoB::touchKeyboardCheckInput() {
	Common::TouchKeyboard::Core &core = _touchKb->core;
	const uint32 now = _vm->_system->getMillis();

	// Only the front event: the stock loop removes exactly one per pass.
	if (!_vm->_eventList.empty()) {
		const Common::Event &e = _vm->_eventList.front().event;
		if (e.type == Common::EVENT_LBUTTONDOWN || e.type == Common::EVENT_LBUTTONUP) {
			// Same conversion as KyraEngine_v1::getMousePos(), for this event's position.
			Common::Point p = e.mouse;
			p.y -= -_vm->_transOffsY;
			if (_vm->_flags.useHiRes) {
				p.x >>= 1;
				p.y >>= 1;
			}
			if (e.type == Common::EVENT_LBUTTONDOWN)
				core.pointerDown(p, now);
			else
				core.pointerUp(p, now);
		}
	}

	// Mouse motion never reaches _eventList, so poll it while a key is held.
	if (core.isCaptured())
		core.pointerMove(_vm->getMousePos(), now);
	core.update(now);

	touchKeyboardRedraw();

	const bool frontKeyDown = !_vm->_eventList.empty() && _vm->_eventList.front().event.type == Common::EVENT_KEYDOWN;
	bool editKeyDownPending = false;
	for (Common::List<KyraEngine_v1::Event>::const_iterator evt = _vm->_eventList.begin(); evt != _vm->_eventList.end(); ++evt) {
		if (evt->event.type == Common::EVENT_KEYDOWN && EoBTouchKeyboard::isEditingInput(evt->event.kbd))
			editKeyDownPending = true;
	}

	return EoBTouchKeyboard::arbitrateTouchInput(core, frontKeyDown, editKeyDownPending, _keyPressed);
}

} // End of namespace Kyra

#endif // ENABLE_EOB
