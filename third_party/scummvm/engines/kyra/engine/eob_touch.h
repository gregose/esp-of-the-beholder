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

#ifndef KYRA_EOB_TOUCH_H
#define KYRA_EOB_TOUCH_H

// Downstream (ESP of the Beholder #7): pure decision helpers for the EOB
// touch controls. They depend on nothing else in the engine, so host tests
// can compile this header on its own. All coordinates are 320x200 game pixels.

namespace Kyra {
namespace EoBTouch {

enum PressResult {
	kPressPending = 0,
	kPressTap,
	kPressLong,
	kPressCancel
};

// Chebyshev distance, so the tolerance is a square around the press point.
inline int moveDistance(int dx, int dy) {
	if (dx < 0)
		dx = -dx;
	if (dy < 0)
		dy = -dy;
	return dx > dy ? dx : dy;
}

// Classifies a press on a hand, face or name strip. maxMove is the largest
// distance from the press point seen so far. inside says whether the latest
// position (the release position once released) is still over the pressed slot.
inline PressResult classifyPress(unsigned int elapsedMs, int maxMove, bool inside, bool released,
                                 unsigned int longPressMs, int moveTolerance) {
	if (maxMove > moveTolerance)
		return kPressCancel;
	if (released)
		return inside ? kPressTap : kPressCancel;
	if (elapsedMs >= longPressMs)
		return inside ? kPressLong : kPressCancel;
	return kPressPending;
}

enum {
	kFirstArrowDef = 49,
	kLastArrowDef = 54
};

struct Area {
	int x, y, w, h;
};

// Enlarged touch areas for the six movement arrows (button defs 49-54 in the
// DOS/Amiga/PC-98/FM-Towns layouts). Together they tile the compass panel
// (x 0-67, y 121-175 inclusive) without gaps or overlap, and no other button in the
// main-view lists reaches into it. The arrow artwork is unchanged.
inline bool arrowArea(int def, Area &area) {
	static const Area areas[] = {
		{ 24, 121, 20, 22 }, // 49 forward
		{ 24, 144, 20, 31 }, // 50 back
		{  0, 144, 23, 31 }, // 51 strafe left
		{ 45, 144, 22, 31 }, // 52 strafe right
		{  0, 121, 23, 22 }, // 53 turn left
		{ 45, 121, 22, 22 }  // 54 turn right
	};
	if (def < kFirstArrowDef || def > kLastArrowDef)
		return false;
	area = areas[def - kFirstArrowDef];
	return true;
}

// Inclusive hit test, matching GUI_EoB::processButtonList.
inline bool areaContains(const Area &area, int x, int y) {
	return x >= area.x && x <= area.x + area.w && y >= area.y && y <= area.y + area.h;
}

inline bool isTurnArrow(int def) {
	return def == 53 || def == 54;
}

inline const char *arrowName(int def) {
	static const char *const names[] = { "forward", "back", "strafe-left", "strafe-right", "turn-left", "turn-right" };
	return (def >= kFirstArrowDef && def <= kLastArrowDef) ? names[def - kFirstArrowDef] : "none";
}

inline unsigned int repeatInterval(int def, unsigned int stepMs, unsigned int turnMs) {
	return isTurnArrow(def) ? turnMs : stepMs;
}

// The memorize/pray menu applies a click on its spell list to the highlighted
// row, which stock code moves to the pointer only on the next frame after a
// hover. A tap warps and clicks in the same frame, so it must target the row
// under the tap instead. entry is GUI_EoB::mapPointToEntry's result for the
// tap; returns the row to act on, or -1 when the tap is not on a listed spell.
inline int memorizeTapRow(int entry, int numEntries) {
	return (entry >= 0 && entry < numEntries) ? entry : -1;
}

// The save/load slot dialog scrolls its 990 slots only with keys or the mouse
// wheel. In touch mode it gets page-up/page-down buttons in the bottom bar,
// between the highlighted-slot counter and Cancel. All values are relative to
// the dialog origin; row values are the hit-test rows of getHighlightSlot.
struct SaveSlotLayout {
	int rowTop, rowPitch, rowH, numRows;
	int counterRight;          // last column used by the "000/989" counter
	int cancelX, cancelY, cancelH;
	int height;
};

enum {
	kSaveSlotPageUp = -1,
	kSaveSlotPageDown = 1,
	kSaveSlotPageButtonW = 28
};

// Invisible touch area for a page button: the full bottom-bar gap below the
// last row, right of the counter and left of Cancel, split in two halves.
inline bool saveSlotPageArea(const SaveSlotLayout &l, int dir, Area &area) {
	int left = l.counterRight + 2;
	int right = l.cancelX - 1;
	int top = l.rowTop + (l.numRows - 1) * l.rowPitch + l.rowH + 1;
	int bottom = l.height - 1;
	if ((dir != kSaveSlotPageUp && dir != kSaveSlotPageDown) || right - left + 1 < 2 * kSaveSlotPageButtonW || bottom < top)
		return false;
	int mid = (left + right) / 2;
	area.x = dir == kSaveSlotPageUp ? left : mid + 1;
	area.y = top;
	area.w = (dir == kSaveSlotPageUp ? mid : right) - area.x;
	area.h = bottom - top;
	return true;
}

// The drawn button: centred in its touch area, on Cancel's row and height.
inline bool saveSlotPageButton(const SaveSlotLayout &l, int dir, Area &button) {
	Area area;
	if (!saveSlotPageArea(l, dir, area))
		return false;
	button.x = area.x + (area.w + 1 - kSaveSlotPageButtonW) / 2;
	button.y = l.cancelY;
	button.w = kSaveSlotPageButtonW;
	button.h = l.cancelH;
	return true;
}

// Page direction for a point relative to the dialog origin, or 0.
inline int saveSlotPageAt(const SaveSlotLayout &l, int x, int y) {
	Area area;
	if (saveSlotPageArea(l, kSaveSlotPageUp, area) && areaContains(area, x, y))
		return kSaveSlotPageUp;
	if (saveSlotPageArea(l, kSaveSlotPageDown, area) && areaContains(area, x, y))
		return kSaveSlotPageDown;
	return 0;
}

// Downstream (ESP of the Beholder #70): in touch mode a tap on the compass
// plate opens the automap. The area covers the bottom-left panel right of
// the arrow areas (x 72-175, y 121-175 inclusive), which holds the compass art
// of both games and no other main-view button. A 4-pixel strip after the
// arrows (x 68-71) stays dead so a slightly wide strafe-right tap cannot open
// the map. The spellbook draws over this panel, so callers must not use the
// area while it is open.
inline void compassArea(Area &area) {
	area.x = 72;
	area.y = 121;
	area.w = 103;
	area.h = 54;
}

// Live button flags for the compass area: left button release only. The
// button list fires a release only when the press used the same flags, so a
// press that starts on an arrow and ends on the compass does nothing.
enum {
	kCompassButtonFlags = 0x400
};

// The map screen's touch controls. Unlike the helpers above, these use
// overlay pixels and half-open rectangles (x < area.x + area.w).
enum AutomapButton {
	kAutomapButtonNone = -1,
	kAutomapFloorUp = 0,
	kAutomapFloorDown,
	kAutomapBack,
	kNumAutomapButtons
};

// Width of the stone button column left of the map. On wide overlays the map
// grid is limited by the height, so the column does not shrink the cells.
inline int automapColumnWidth(int overlayWidth) {
	int w = overlayWidth / 9;
	return w < 64 ? 64 : (w > 200 ? 200 : w);
}

// Square buttons inside the column: floor up and floor down at the top,
// Back at the bottom, away from the floor buttons.
inline void automapButtons(int colX, int colY, int colW, int colH, Area out[kNumAutomapButtons]) {
	int pad = colW / 12;
	if (pad < 4)
		pad = 4;
	int size = colW - 2 * pad;
	int maxSize = (colH - 4 * pad) / 3;
	if (size > maxSize)
		size = maxSize;
	if (size < 1)
		size = 1;
	int x = colX + (colW - size) / 2;
	out[kAutomapFloorUp].x = out[kAutomapFloorDown].x = out[kAutomapBack].x = x;
	out[kAutomapFloorUp].y = colY + pad;
	out[kAutomapFloorDown].y = out[kAutomapFloorUp].y + size + pad;
	out[kAutomapBack].y = colY + colH - pad - size;
	for (int i = 0; i < kNumAutomapButtons; ++i)
		out[i].w = out[i].h = size;
}

inline int automapButtonAt(const Area buttons[kNumAutomapButtons], int x, int y) {
	for (int i = 0; i < kNumAutomapButtons; ++i) {
		const Area &a = buttons[i];
		if (x >= a.x && x < a.x + a.w && y >= a.y && y < a.y + a.h)
			return i;
	}
	return kAutomapButtonNone;
}

// The level the map would show after one floor step, matching the automap's
// keyboard browsing: the nearest level in that direction whose bit (level - 1)
// is set in visitedFlags, or level itself when there is none. dir < 0 steps
// up the dungeon (towards level 1), dir > 0 down.
inline int automapStepLevel(int level, int dir, unsigned int visitedFlags, int numLevels) {
	for (int i = level + (dir < 0 ? -1 : 1); i > 0 && i <= numLevels; i += dir < 0 ? -1 : 1) {
		if (visitedFlags & (1u << (i - 1)))
			return i;
	}
	return level;
}

// Maps a completed button tap to the automap loop's action. pressed is the
// button under the press, released the one under the release; a release off
// the pressed button or on a disabled one cancels.
inline int automapTapAction(int pressed, int released, unsigned int enabledMask) {
	if (pressed == kAutomapButtonNone || pressed != released || !(enabledMask & (1u << pressed)))
		return kAutomapButtonNone;
	return pressed;
}

// Downstream (ESP of the Beholder #33): one-finger swipes on the 3D view.
// The view is the 176x120 scene block KyraRpgEngine::drawVcnBlocks copies to
// (sceneXoffset, 0); inclusive bounds as in areaContains.
inline void sceneViewport(int sceneXoffset, Area &area) {
	area.x = sceneXoffset;
	area.y = 0;
	area.w = 175;
	area.h = 119;
}

enum SwipeResult {
	kSwipePending = 0,
	kSwipeTap,        // the press is a tap (or a v1 long-press): replay it
	kSwipeForward,
	kSwipeBack,
	kSwipeTurnLeft,
	kSwipeTurnRight,
	kSwipeAmbiguous,  // reached the swipe distance, but ended short or too diagonal: no action
	kSwipeTimeout     // still moving after maxMs: no action
};

// Direction of a finished stroke from its press-to-release displacement
// (game pixels, y grows downwards). The longer axis must reach minDistance and
// be at least 1.5 times the shorter one; anything else is ambiguous. Up and
// down step, left and right turn; there is no swipe strafe.
inline SwipeResult swipeDirection(int dx, int dy, int minDistance) {
	int ax = dx < 0 ? -dx : dx;
	int ay = dy < 0 ? -dy : dy;
	int major = ax > ay ? ax : ay;
	int minor = ax > ay ? ay : ax;
	if (major < minDistance || 2 * major < 3 * minor)
		return kSwipeAmbiguous;
	if (ay > ax)
		return dy < 0 ? kSwipeForward : kSwipeBack;
	return dx < 0 ? kSwipeTurnLeft : kSwipeTurnRight;
}

// Classifies a press that started in the 3D view. maxMove is the largest
// Chebyshev distance from the press point seen so far; dx/dy is the latest
// (release) position minus the press point. A press that never strays
// minDistance (at least moveTolerance + 1) from its start is jitter and stays a
// tap, acting on release; within moveTolerance it also acts when held for
// longPressMs (v1 behaviour, where the view acted on the press). Once it
// reaches minDistance it can only become one swipe or nothing, never a tap.
inline SwipeResult classifySwipe(unsigned int elapsedMs, int maxMove, int dx, int dy, bool released,
                                 unsigned int longPressMs, int moveTolerance, int minDistance, unsigned int maxMs) {
	if (minDistance <= moveTolerance)
		minDistance = moveTolerance + 1;
	if (maxMove < minDistance) {
		if (released || (maxMove <= moveTolerance && elapsedMs >= longPressMs))
			return kSwipeTap;
		return kSwipePending;
	}
	if (elapsedMs > maxMs)
		return kSwipeTimeout;
	if (!released)
		return kSwipePending;
	return swipeDirection(dx, dy, minDistance);
}

// The movement arrow (button def, see arrowArea) a swipe stands for, or -1.
inline int swipeArrowDef(SwipeResult r) {
	switch (r) {
	case kSwipeForward:
		return 49;
	case kSwipeBack:
		return 50;
	case kSwipeTurnLeft:
		return 53;
	case kSwipeTurnRight:
		return 54;
	default:
		return -1;
	}
}

inline const char *swipeName(SwipeResult r) {
	static const char *const names[] = { "pending", "tap", "up", "down", "left", "right", "ambiguous", "timeout" };
	return (r >= kSwipePending && r <= kSwipeTimeout) ? names[r] : "none";
}

// Millisecond clock comparison that survives the 32-bit counter wrapping.
inline bool timeReached(unsigned int now, unsigned int due) {
	return (int)(now - due) >= 0;
}

} // End of namespace EoBTouch
} // End of namespace Kyra

#endif
