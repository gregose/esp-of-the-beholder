// SPDX-License-Identifier: GPL-3.0-or-later
#include "esp_idf_version.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_psram.h"
#include "sdkconfig.h"

#include "board_sunton.h"
#include "device_input.h"

#ifndef PROJECT_SOURCE_REV
#error "PROJECT_SOURCE_REV must be supplied by the reproducible build"
#endif

static const char *TAG = "beholder";

void app_main(void)
{
    ESP_LOGI(TAG, "M2 Sunton smoke firmware");
    ESP_LOGI(TAG, "source=%s idf=%s target=%s",
             PROJECT_SOURCE_REV, esp_get_idf_version(), CONFIG_IDF_TARGET);
    ESP_LOGI(TAG, "psram detected=%u bytes; free internal=%u psram=%u",
             (unsigned)(esp_psram_is_initialized() ? esp_psram_get_size() : 0),
             (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL),
             (unsigned)heap_caps_get_free_size(MALLOC_CAP_SPIRAM));
    esp_err_t err = sunton_display_init();
    ESP_LOGI(TAG, "display initialization: %s", esp_err_to_name(err));
    if (!device_start()) {
        ESP_LOGE(TAG, "serial/input endpoint unavailable");
        return;
    }
    err = sunton_touch_init();
    ESP_LOGI(TAG, "touch initialization: %s", esp_err_to_name(err));
    err = sunton_sd_smoke();
    ESP_LOGI(TAG, "read-only SD check: %s", esp_err_to_name(err));
    ESP_LOGI(TAG, "ready free internal=%u psram=%u",
             (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL),
             (unsigned)heap_caps_get_free_size(MALLOC_CAP_SPIRAM));
}
