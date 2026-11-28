// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

/* Private to the Waveshare ESP32-P4-WIFI6-Touch-LCD-5 board files. */

#include "panel_rotate.h"

enum {
    WAVESHARE_P4_LOGICAL_WIDTH = 1280,
    WAVESHARE_P4_LOGICAL_HEIGHT = 720,
};

/* Landscape presentation on the portrait-native 720x1280 panel. Display and
 * touch share this constant so their mappings cannot diverge. */
#define WAVESHARE_P4_PANEL_ROTATION PANEL_ROTATE_90
