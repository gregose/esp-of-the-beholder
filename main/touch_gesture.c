// SPDX-License-Identifier: GPL-3.0-or-later
#include "touch_gesture.h"

#include <stdatomic.h>

enum { IDLE, PRESSED, DRAIN };

static _Atomic uint32_t current_mode;

void touch_gesture_set_text_entry(bool active)
{
    uint32_t previous = atomic_load_explicit(&current_mode, memory_order_relaxed);
    // The generation exposes even a begin/end pair missed between touch polls.
    uint32_t next = ((previous + 2u) & ~1u) | (active ? TOUCH_MODE_TEXT_ENTRY : 0u);
    atomic_store_explicit(&current_mode, next, memory_order_release);
}

uint32_t touch_gesture_mode(void)
{
    return atomic_load_explicit(&current_mode, memory_order_acquire);
}

static size_t emit(touch_mouse_event_t *out, uint8_t action, uint16_t x, uint16_t y)
{
    *out = (touch_mouse_event_t){action, TOUCH_MOUSE_LEFT, x, y};
    return 1;
}

static const touch_contact_t *find_primary(const touch_gesture_t *s,
                                           const touch_contact_t *contacts, size_t count)
{
    for (size_t i = 0; i < count; ++i) {
        if (contacts[i].id == s->primary_id) return &contacts[i];
    }
    return NULL;
}

size_t touch_gesture_update(touch_gesture_t *s, const touch_contact_t *contacts,
                           size_t count, touch_mouse_event_t *out)
{
    uint32_t mode = touch_gesture_mode();
    if (s->mode != mode) {
        s->mode = mode;
        // A press must not cross into or out of text entry: release it and
        // require every finger to lift before the next press.
        if (s->phase == PRESSED) {
            const touch_contact_t *primary = find_primary(s, contacts, count);
            if (primary) {
                s->last_x = primary->x;
                s->last_y = primary->y;
            }
            s->phase = count ? DRAIN : IDLE;
            return emit(out, TOUCH_MOUSE_UP, s->last_x, s->last_y);
        }
    }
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

    const touch_contact_t *primary = find_primary(s, contacts, count);
    if (!primary) {
        s->phase = count ? DRAIN : IDLE;
        return emit(out, TOUCH_MOUSE_UP, s->last_x, s->last_y);
    }
    if (primary->x == s->last_x && primary->y == s->last_y) return 0;
    s->last_x = primary->x;
    s->last_y = primary->y;
    return emit(out, TOUCH_MOUSE_MOVE, s->last_x, s->last_y);
}
