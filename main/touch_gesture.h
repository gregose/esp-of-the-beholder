// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <stddef.h>
#include <stdint.h>

enum { TOUCH_CHORD_MS = 50, TOUCH_DRAG_SLOP = 12 };
enum { TOUCH_MOUSE_DOWN = 0, TOUCH_MOUSE_MOVE = 1, TOUCH_MOUSE_UP = 2 };
enum { TOUCH_MOUSE_LEFT = 0, TOUCH_MOUSE_RIGHT = 1 };

typedef struct {
    uint8_t id;
    uint16_t x, y;
} touch_contact_t;

typedef struct {
    uint8_t action, button;
    uint16_t x, y;
} touch_mouse_event_t;

typedef struct {
    uint8_t phase, primary_id;
    uint16_t start_x, start_y, last_x, last_y;
    uint32_t started;
} touch_gesture_t;

#ifdef __cplusplus
extern "C" {
#endif

/* Call with the latest complete contact snapshot, including idle timer ticks.
 * Zero-initialize state; output needs room for at least two events. */
size_t touch_gesture_update(touch_gesture_t *state, const touch_contact_t *contacts,
                           size_t count, uint32_t now, touch_mouse_event_t output[2]);

#ifdef __cplusplus
}
#endif
