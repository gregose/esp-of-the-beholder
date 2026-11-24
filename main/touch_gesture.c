// SPDX-License-Identifier: GPL-3.0-or-later
#include "touch_gesture.h"

enum { IDLE, PRESSED, DRAIN };

static size_t emit(touch_mouse_event_t *out, uint8_t action, uint16_t x, uint16_t y)
{
    *out = (touch_mouse_event_t){action, TOUCH_MOUSE_LEFT, x, y};
    return 1;
}

size_t touch_gesture_update(touch_gesture_t *s, const touch_contact_t *contacts,
                           size_t count, touch_mouse_event_t *out)
{
    if (s->phase == DRAIN) {
        if (!count) s->phase = IDLE;
        return 0;
    }
    if (s->phase == IDLE) {
        if (!count) return 0;
        s->primary_id = contacts[0].id;
        s->last_x = contacts[0].x;
        s->last_y = contacts[0].y;
        s->phase = PRESSED;
        return emit(out, TOUCH_MOUSE_DOWN, s->last_x, s->last_y);
    }

    const touch_contact_t *primary = NULL;
    for (size_t i = 0; i < count; ++i) {
        if (contacts[i].id == s->primary_id) primary = &contacts[i];
    }
    if (!primary) {
        s->phase = count ? DRAIN : IDLE;
        return emit(out, TOUCH_MOUSE_UP, s->last_x, s->last_y);
    }
    if (primary->x == s->last_x && primary->y == s->last_y) return 0;
    s->last_x = primary->x;
    s->last_y = primary->y;
    return emit(out, TOUCH_MOUSE_MOVE, s->last_x, s->last_y);
}
