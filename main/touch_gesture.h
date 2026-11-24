// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <stddef.h>
#include <stdint.h>

enum { TOUCH_MOUSE_DOWN = 0, TOUCH_MOUSE_MOVE = 1, TOUCH_MOUSE_UP = 2 };
enum { TOUCH_MOUSE_LEFT = 0 };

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
    uint16_t last_x, last_y;
} touch_gesture_t;

#ifdef __cplusplus
extern "C" {
#endif

/* Call with each complete contact snapshot; zero-initialize state.
 * The first contact is a left button press, released when that finger lifts.
 * Additional contacts are ignored. After a release, every finger must lift
 * before another press can start. Returns the number of events (0 or 1). */
size_t touch_gesture_update(touch_gesture_t *state, const touch_contact_t *contacts,
                           size_t count, touch_mouse_event_t *output);

#ifdef __cplusplus
}
#endif
