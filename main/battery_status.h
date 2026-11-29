// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <stdbool.h>
#include <stdint.h>

typedef enum {
    BATTERY_UNKNOWN,
    BATTERY_CRITICAL,
    BATTERY_LOW,
    BATTERY_ONE_BAR,
    BATTERY_TWO_BARS,
    BATTERY_THREE_BARS,
    BATTERY_FOUR_BARS,
} battery_level_t;

typedef struct {
    battery_level_t level;
    int filtered_mv;
    int seed_mv[5];
    unsigned good_samples;
    uint32_t sample_ms;
    uint32_t rise_ms;
} battery_status_t;

void battery_status_init(battery_status_t *status, uint32_t sample_ms);
/* Values are calibrated battery millivolts, not ADC input millivolts.
 * Any failed/out-of-range/unstable window resets to unknown; recovery requires
 * five good windows. This is an estimated voltage level, never SOC. */
battery_level_t battery_status_sample(battery_status_t *status, bool valid, int mv,
                                      int spread_mv);
