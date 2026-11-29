// SPDX-License-Identifier: GPL-3.0-or-later
#include "battery_status.h"

#include <string.h>

static const int thresholds[] = {3400, 3550, 3680, 3800, 3950};

static battery_level_t classify(int mv)
{
    for (unsigned i = 0; i < sizeof(thresholds) / sizeof(thresholds[0]); ++i) {
        if (mv < thresholds[i]) {
            return (battery_level_t)(BATTERY_CRITICAL + i);
        }
    }
    return BATTERY_FOUR_BARS;
}

void battery_status_init(battery_status_t *s, uint32_t sample_ms)
{
    memset(s, 0, sizeof(*s));
    s->sample_ms = sample_ms;
}

battery_level_t battery_status_sample(battery_status_t *s, bool valid, int mv,
                                      int spread_mv)
{
    if (!valid || mv < 2500 || mv > 4450 || spread_mv > 300) {
        const uint32_t interval = s->sample_ms;
        battery_status_init(s, interval);
        return s->level;
    }
    if (s->good_samples < 5) {
        s->seed_mv[s->good_samples++] = mv;
        if (s->good_samples == 5) {
            for (unsigned i = 1; i < 5; ++i) {
                int value = s->seed_mv[i];
                unsigned j = i;
                while (j && s->seed_mv[j - 1] > value) {
                    s->seed_mv[j] = s->seed_mv[j - 1];
                    --j;
                }
                s->seed_mv[j] = value;
            }
            s->filtered_mv = s->seed_mv[2];
            s->level = classify(s->filtered_mv);
        }
        return s->level;
    }
    /* Time constant about 30 s, independent of the configured cadence. */
    s->filtered_mv += (int)(((int64_t)(mv - s->filtered_mv) * s->sample_ms) /
                            (30000 + s->sample_ms));
    const battery_level_t lower = classify(s->filtered_mv);
    if (lower < s->level) {
        s->level = lower;
        s->rise_ms = 0;
    } else if (s->level < BATTERY_FOUR_BARS &&
               s->filtered_mv >= thresholds[s->level - BATTERY_CRITICAL] + 40) {
        s->rise_ms += s->sample_ms;
        if (s->rise_ms >= 60000) {
            ++s->level;
            s->rise_ms = 0;
        }
    } else {
        s->rise_ms = 0;
    }
    return s->level;
}
