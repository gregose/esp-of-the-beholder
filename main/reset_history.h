// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#ifdef __cplusplus
extern "C" {
#endif

/* With CONFIG_BEHOLDER_RESET_HISTORY, append this boot's reset cause to a
 * small NVS ring so power-path resets can be read back after USB returns.
 * Both calls are no-ops when the option is disabled. */
void reset_history_record(void);
void reset_history_log(void);

#ifdef __cplusplus
}
#endif
