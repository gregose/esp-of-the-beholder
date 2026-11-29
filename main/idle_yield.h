// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <stdbool.h>
#include <stdint.h>

/* Longest the ScummVM task may run without sleeping before an event poll
 * forces a one-tick sleep, so the idle task on its core can run (#81). */
#define IDLE_YIELD_MAX_BUSY_US 100000

typedef struct {
    int64_t last_sleep_us;
} idle_yield_t;

#ifdef __cplusplus
extern "C" {
#endif

/* Record that the task just slept (delayMillis with at least one tick). */
void idle_yield_slept(idle_yield_t *state, int64_t now_us);

/* True when the task has busy-polled for IDLE_YIELD_MAX_BUSY_US without
 * sleeping. The caller must then sleep and call idle_yield_slept(). */
bool idle_yield_due(const idle_yield_t *state, int64_t now_us);

#ifdef __cplusplus
}
#endif
