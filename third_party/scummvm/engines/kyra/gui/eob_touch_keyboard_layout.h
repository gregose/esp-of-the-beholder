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
 * EOB layout data for the touch keyboard. All coordinates are EOB 320x200
 * game pixels. The renderer (gui_eob_touchkb.cpp) draws every key with the
 * game's own routines, fonts and palette, so this table is the only asset
 * the keyboard needs.
 */

#ifndef KYRA_EOB_TOUCH_KEYBOARD_LAYOUT_H
#define KYRA_EOB_TOUCH_KEYBOARD_LAYOUT_H

#include "common/touch_keyboard.h"
#include "common/util.h"

namespace Kyra {
namespace EoBTouchKeyboard {

using namespace Common::TouchKeyboard;

enum {
	kPanelX = 0, kPanelY = 60, kPanelW = 320, kPanelH = 140,
	kFieldX = 6, kFieldY = 65, kFieldW = 308, kFieldH = 17,

	// getTextInput works on an 8 px column grid (text at x << 3, cursor at
	// (x + pos) << 3). The echo field therefore starts on a column, not at an
	// arbitrary pixel: column 2 = x 16. The longest caller (save names, 19
	// chars) backs up columns 1..21 = x 8..175, inside the inset box.
	kFieldTextCol = 2,
	kFieldTextX = kFieldTextCol << 3,
	kFieldTextY = 69,               // 9 px text height centred in the 15 px inner box

	kKeyW = 29, kKeyH = 26,         // 31 x 28 full-pitch cells
	kLabelYOffs = (kKeyH - 7) >> 1  // GUI_EoB::drawMenuButton centring rule
};

enum { kPageLetters = 0, kPageSymbols = 1 };

#define K(lab, x, y, w, act, ch, fl, pg) { lab, x, y, w, kKeyH, act, ch, fl, pg }
#define C(lab, x, y) K(lab, x, y, kKeyW, kActChar, lab[0], 0, 0)

// DOS EOB forces upper case (_textInputForceUppercase), so there is no Shift.
static const KeyDef kLetters[] = {
	C("Q",   6, 86), C("W",  37, 86), C("E",  68, 86), C("R",  99, 86), C("T", 130, 86),
	C("Y", 161, 86), C("U", 192, 86), C("I", 223, 86), C("O", 254, 86), C("P", 285, 86),

	C("A",  21, 114), C("S",  52, 114), C("D",  83, 114), C("F", 114, 114), C("G", 145, 114),
	C("H", 176, 114), C("J", 207, 114), C("K", 238, 114), C("L", 269, 114),

	K("123",   6, 142, 45, kActPage, 0, 0, kPageSymbols),
	C("Z",  53, 142), C("X",  84, 142), C("C", 115, 142), C("V", 146, 142),
	C("B", 177, 142), C("N", 208, 142), C("M", 239, 142),
	K("DEL", 270, 142, 44, kActBackspace, 0, kKeyRepeats, 0),

	K("CANCEL",   6, 170,  60, kActCancel, 0,   0, 0),
	K("HIDE",    68, 170,  44, kActHide,   0,   0, 0),
	K("SPACE",  114, 170, 138, kActChar,   ' ', 0, 0),
	K("DONE",   254, 170,  60, kActDone,   0,   0, 0),
};

// Every symbol must pass the glyph check (docs/touch-keyboard.md) in both games before
// shipping; replace or drop any that render badly and record the result.
static const KeyDef kSymbols[] = {
	C("1",   6, 86), C("2",  37, 86), C("3",  68, 86), C("4",  99, 86), C("5", 130, 86),
	C("6", 161, 86), C("7", 192, 86), C("8", 223, 86), C("9", 254, 86), C("0", 285, 86),

	C("-",  21, 114), C("/",  52, 114), C(":",  83, 114), C(";", 114, 114), C("(", 145, 114),
	C(")", 176, 114), C("!", 207, 114), C("?", 238, 114), C("'", 269, 114),

	K("ABC",   6, 142, 45, kActPage, 0, 0, kPageLetters),
	C(".",  53, 142), C(",",  84, 142), C("+", 115, 142), C("=", 146, 142),
	C("*", 177, 142), C("#", 208, 142), C("&", 239, 142),
	K("DEL", 270, 142, 44, kActBackspace, 0, kKeyRepeats, 0),

	K("CANCEL",   6, 170,  60, kActCancel, 0,   0, 0),
	K("HIDE",    68, 170,  44, kActHide,   0,   0, 0),
	K("SPACE",  114, 170, 138, kActChar,   ' ', 0, 0),
	K("DONE",   254, 170,  60, kActDone,   0,   0, 0),
};

// Shown while the keyboard is collapsed, in the same row as the open
// keyboard's bottom keys: CANCEL where it was, KEYBOARD towards DONE. The
// dialog stays modal; these and a tap on the caller's field are the only
// touch actions while collapsed.
static const KeyDef kCollapsedKeys[] = {
	K("CANCEL",     6, 170, 60, kActCancel, 0, 0, 0),
	K("KEYBOARD", 218, 170, 96, kActShow,   0, 0, 0),
};

#undef C
#undef K

// Index of CANCEL on both pages (same position), for Core::setKeyEnabled.
enum { kCancelKeyIndex = 28, kCollapsedCancelIndex = 0 };

// Extra touch margin around the caller's own field for reopening.
enum { kReopenMargin = 8 };

static const PageDef kPages[] = {
	{ kLetters, ARRAYSIZE(kLetters) },
	{ kSymbols, ARRAYSIZE(kSymbols) },
};

static const PageDef kCollapsed = { kCollapsedKeys, ARRAYSIZE(kCollapsedKeys) };

static const LayoutDef kLayout = {
	Common::Rect(kPanelX, kPanelY, kPanelX + kPanelW, kPanelY + kPanelH),
	Common::Rect(kFieldX, kFieldY, kFieldX + kFieldW, kFieldY + kFieldH),
	kFieldTextX, 8,
	kPages, ARRAYSIZE(kPages),
	400, 100,
	&kCollapsed
};

} // End of namespace EoBTouchKeyboard
} // End of namespace Kyra

#endif
