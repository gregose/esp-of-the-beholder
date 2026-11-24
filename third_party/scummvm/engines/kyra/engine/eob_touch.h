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

} // End of namespace EoBTouch
} // End of namespace Kyra

#endif
