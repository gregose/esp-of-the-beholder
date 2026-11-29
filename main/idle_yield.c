// SPDX-License-Identifier: GPL-3.0-or-later
#include "idle_yield.h"

void idle_yield_slept(idle_yield_t *state, int64_t now_us)
{
    state->last_sleep_us = now_us;
}

bool idle_yield_due(const idle_yield_t *state, int64_t now_us)
{
    return now_us - state->last_sleep_us >= IDLE_YIELD_MAX_BUSY_US;
}
