// SPDX-License-Identifier: GPL-3.0-or-later
#include "esp_idf_version.h"
#include "esp_log.h"
#include "sdkconfig.h"

#ifndef PROJECT_SOURCE_REV
#error "PROJECT_SOURCE_REV must be supplied by the reproducible build"
#endif

static const char *TAG = "beholder";

void app_main(void)
{
    ESP_LOGI(TAG, "M1 firmware foundation ready");
    ESP_LOGI(TAG, "source=%s idf=%s target=%s",
             PROJECT_SOURCE_REV, esp_get_idf_version(), CONFIG_IDF_TARGET);
}
