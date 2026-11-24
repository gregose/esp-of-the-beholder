// SPDX-License-Identifier: GPL-3.0-or-later
#include "touch_gesture.h"

enum { IDLE, PENDING, LEFT, DRAIN };

static touch_mouse_event_t event(uint8_t action, uint8_t button, uint16_t x, uint16_t y)
{
    return (touch_mouse_event_t){action, button, x, y};
}

size_t touch_gesture_update(touch_gesture_t *s, const touch_contact_t *contacts,
                           size_t count, uint32_t now, touch_mouse_event_t out[2])
{
    if (s->phase == DRAIN) {
        if (!count) s->phase = IDLE;
        return 0;
    }
    if (s->phase == IDLE) {
        if (!count) return 0;
        s->primary_id = contacts[0].id;
        s->start_x = s->last_x = contacts[0].x;
        s->start_y = s->last_y = contacts[0].y;
        s->started = now;
        s->phase = PENDING;
    }

    const touch_contact_t *primary = NULL;
    for (size_t i = 0; i < count; ++i) {
        if (contacts[i].id == s->primary_id) primary = &contacts[i];
    }
    size_t n = 0;
    if (s->phase == PENDING) {
        int dx = primary ? (int)primary->x - s->start_x : 0;
        int dy = primary ? (int)primary->y - s->start_y : 0;
        if (dx * dx + dy * dy > TOUCH_DRAG_SLOP * TOUCH_DRAG_SLOP ||
            (uint32_t)(now - s->started) >= TOUCH_CHORD_MS) {
            out[n++] = event(TOUCH_MOUSE_DOWN, TOUCH_MOUSE_LEFT, s->start_x, s->start_y);
            s->phase = LEFT;
        } else if (count >= 2 && primary) {
            out[n++] = event(TOUCH_MOUSE_DOWN, TOUCH_MOUSE_RIGHT, s->start_x, s->start_y);
            out[n++] = event(TOUCH_MOUSE_UP, TOUCH_MOUSE_RIGHT, s->start_x, s->start_y);
            s->phase = DRAIN;
            return n;
        } else if (!primary) {
            out[n++] = event(TOUCH_MOUSE_DOWN, TOUCH_MOUSE_LEFT, s->start_x, s->start_y);
            out[n++] = event(TOUCH_MOUSE_UP, TOUCH_MOUSE_LEFT, s->last_x, s->last_y);
            s->phase = count ? DRAIN : IDLE;
            return n;
        }
    }
    if (s->phase == LEFT) {
        if (!primary) {
            out[n++] = event(TOUCH_MOUSE_UP, TOUCH_MOUSE_LEFT, s->last_x, s->last_y);
            s->phase = count ? DRAIN : IDLE;
        } else if (primary->x != s->last_x || primary->y != s->last_y) {
            out[n++] = event(TOUCH_MOUSE_MOVE, TOUCH_MOUSE_LEFT, primary->x, primary->y);
        }
    }
    if (primary) {
        s->last_x = primary->x;
        s->last_y = primary->y;
    }
    return n;
}
