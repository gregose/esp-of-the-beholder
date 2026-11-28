// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

/* Private to the Waveshare ESP32-P4-WIFI6-Touch-LCD-5 board files. */

#include "driver/i2c_master.h"
#include "esp_err.h"
#include "panel_rotate.h"

enum {
    WAVESHARE_P4_LOGICAL_WIDTH = 1280,
    WAVESHARE_P4_LOGICAL_HEIGHT = 720,
};

/* Landscape presentation on the portrait-native 720x1280 panel. Display and
 * touch share this constant so their mappings cannot diverge. */
#define WAVESHARE_P4_PANEL_ROTATION PANEL_ROTATE_90

/* The I2C master bus on SDA GPIO7 / SCL GPIO8 shared by GT911 touch and the
 * ES8311 codec; created on first use. Callers must not delete it. */
esp_err_t waveshare_p4_i2c_bus(i2c_master_bus_handle_t *bus);
