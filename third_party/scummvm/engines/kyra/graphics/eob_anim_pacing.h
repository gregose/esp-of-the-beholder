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

#ifndef KYRA_EOB_ANIM_PACING_H
#define KYRA_EOB_ANIM_PACING_H

// Downstream (ESP of the Beholder #35): frame pacing for the EOB particle
// effects (Screen_EoB::drawExplosion and drawVortex). It depends on nothing
// else in the engine, so host tests can compile this header on its own.
//
// Times are milliseconds; frameTimer and frameDelay are milliseconds << 8,
// relative to start, as in the upstream loops. Upstream pushes start forward
// by a slow update's excess over one frame but schedules the next frame only
// one frame after the previous deadline, so that frame is already due when
// the slow update returns. If every update overruns (a full present on the
// Sunton panel waits for its ~31 ms refresh, beyond the backend's 30 Hz
// limit), the loop presents after every particle step and a 0.5 s explosion
// takes minutes. After an overrun, the next frame is instead due one frame
// after the update ended. Fast updates keep the upstream schedule.

namespace Kyra {
namespace EoBAnimPacing {

template<typename T>
inline bool frameDue(T now, T start, T frameTimer) {
	return now >= start + (frameTimer >> 8);
}

// began/ended bracket the updateScreen() call made because frameDue() was true.
template<typename T>
inline void framePresented(T began, T ended, T frameDelay, T &start, T &frameTimer) {
	T diff = (ended - began) << 8;
	if (diff > frameDelay && diff < 0x80000000u) {
		start += (diff - frameDelay) >> 8;
		frameTimer = ((ended - start) << 8) + frameDelay;
	} else {
		frameTimer += frameDelay;
	}
}

} // End of namespace EoBAnimPacing
} // End of namespace Kyra

#endif
