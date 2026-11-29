// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include "battery_status.h"
#include "esp_err.h"

esp_err_t waveshare_battery_start(void);
battery_level_t waveshare_battery_level(void);
