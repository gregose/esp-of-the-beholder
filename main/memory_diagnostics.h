// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#ifdef __cplusplus
extern "C" {
#endif

void memory_diagnostics_init(void);
void memory_checkpoint(const char *label);

#ifdef __cplusplus
}
#endif
