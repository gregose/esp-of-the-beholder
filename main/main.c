// SPDX-License-Identifier: GPL-3.0-or-later
#include "esp_idf_version.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_littlefs.h"
#include "esp_psram.h"
#include "sdkconfig.h"

#include "board.h"
#include "device_input.h"
#include "reset_history.h"

#ifndef PROJECT_SOURCE_REV
#error "PROJECT_SOURCE_REV must be supplied by the reproducible build"
#endif

static const char *TAG = "beholder";
extern esp_err_t scummvm_backend_start(void);

void app_main(void)
{
    ESP_LOGI(TAG, "M3 " BOARD_NAME " ScummVM/Kyra firmware");
    ESP_LOGI(TAG, "source=%s idf=%s target=%s",
             PROJECT_SOURCE_REV, esp_get_idf_version(), CONFIG_IDF_TARGET);
    ESP_LOGI(TAG, "psram detected=%u bytes; free internal=%u psram=%u",
             (unsigned)(esp_psram_is_initialized() ? esp_psram_get_size() : 0),
             (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL),
             (unsigned)heap_caps_get_free_size(MALLOC_CAP_SPIRAM));
    reset_history_record();
    esp_err_t err = board_display_init();
    ESP_LOGI(TAG, "display initialization: %s", esp_err_to_name(err));
    if (err != ESP_OK) {
        return;
    }
    if (!device_start()) {
        ESP_LOGE(TAG, "serial/input endpoint unavailable; game may still start");
    }
    err = board_touch_init();
    ESP_LOGI(TAG, "touch initialization: %s", esp_err_to_name(err));
    err = board_sd_mount_readonly();
    ESP_LOGI(TAG, "read-only SD mount: %s", esp_err_to_name(err));
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "ScummVM not started because the read-only game-data mount failed");
        return;
    }
    esp_vfs_littlefs_conf_t data_fs = {
        .base_path = "/scummvm-data",
        .partition_label = "scummdata",
        .format_if_mount_failed = false,
        .dont_mount = false,
    };
    err = esp_vfs_littlefs_register(&data_fs);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "engine-data LittleFS mount failed: %s", esp_err_to_name(err));
        return;
    }
    size_t total = 0, used = 0;
    if (esp_littlefs_info("scummdata", &total, &used) == ESP_OK) {
        ESP_LOGI(TAG, "engine-data LittleFS mounted: %u/%u bytes used",
                 (unsigned)used, (unsigned)total);
    }
    ESP_LOGI(TAG, "starting ScummVM; free internal=%u psram=%u",
             (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL),
             (unsigned)heap_caps_get_free_size(MALLOC_CAP_SPIRAM));
    err = scummvm_backend_start();
    ESP_LOGI(TAG, "ScummVM task start: %s", esp_err_to_name(err));
}
