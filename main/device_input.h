// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

bool device_submit_input(uint8_t opcode, const uint8_t *payload, size_t length, bool physical);
bool device_start(void);
