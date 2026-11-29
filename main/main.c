// SPDX-License-Identifier: GPL-3.0-or-later
#include <stdio.h>
#include <string.h>

#include "esp_idf_version.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_littlefs.h"
#include "esp_psram.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "sdkconfig.h"

#include "board.h"
#include "boot_screen.h"
#include "device_input.h"
#include "game_catalog.h"
#include "resume_state.h"
#include "scummvm_backend.h"

#ifndef PROJECT_SOURCE_REV
#error "PROJECT_SOURCE_REV must be supplied by the reproducible build"
#endif

static const char *TAG = "beholder";
static const char *const GAMES_ROOT = "/sdcard/games";

#if CONFIG_BEHOLDER_RESUME_ON_BOOT
/* A valid resume record for a supported game that is still on the card skips
 * the selector (#68, #71). Returns the catalog index or -1. */
static int resume_game(game_presence_t *presence)
{
    resume_record_t record;
    if (!resume_record_read(RESUME_RECORD_PATH, &record)) return -1;
    const int game = game_catalog_find(record.game);
    if (game < 0) {
        ESP_LOGW(TAG, "resume record names unsupported game %s; showing the selector", record.game);
        return -1;
    }
    /* Legacy records have no path; keep the scanned directory then. */
    if (record.path[0] && game_catalog_dir_has_game(record.path, (size_t)game)) {
        snprintf(presence[game].path, sizeof(presence[game].path), "%s", record.path);
        presence[game].found = true;
    }
    if (!presence[game].found) {
        ESP_LOGW(TAG, "resume game %s is not on the SD card; showing the selector", record.game);
        return -1;
    }
    ESP_LOGI(TAG, "resuming %s (%s) from %s", record.game, record.save, presence[game].path);
    return game;
}
#endif

void app_main(void)
{
    ESP_LOGI(TAG, "M3 " BOARD_NAME " ScummVM/Kyra firmware");
    ESP_LOGI(TAG, "source=%s idf=%s target=%s",
             PROJECT_SOURCE_REV, esp_get_idf_version(), CONFIG_IDF_TARGET);
    ESP_LOGI(TAG, "psram detected=%u bytes; free internal=%u psram=%u",
             (unsigned)(esp_psram_is_initialized() ? esp_psram_get_size() : 0),
             (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL),
             (unsigned)heap_caps_get_free_size(MALLOC_CAP_SPIRAM));
    esp_err_t err = board_display_init();
    ESP_LOGI(TAG, "display initialization: %s", esp_err_to_name(err));
    if (err != ESP_OK) {
        return;
    }
    const int64_t splash_us = esp_timer_get_time();
    err = boot_screen_splash();
    ESP_LOGI(TAG, "boot splash: %s at %lld ms", esp_err_to_name(err), splash_us / 1000);
    if (!device_start()) {
        ESP_LOGE(TAG, "serial/input endpoint unavailable; game may still start");
    }
    err = board_touch_init();
    ESP_LOGI(TAG, "touch initialization: %s", esp_err_to_name(err));
    err = board_sd_mount_readonly();
    ESP_LOGI(TAG, "read-only SD mount: %s", esp_err_to_name(err));
    const bool sd_mounted = err == ESP_OK;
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

    game_presence_t presence[GAME_CATALOG_MAX];
    const int64_t scan_us = esp_timer_get_time();
    size_t found = 0;
    if (sd_mounted) {
        found = game_catalog_scan(GAMES_ROOT, presence);
    } else {
        ESP_LOGE(TAG, "read-only game-data mount failed; every game shows as not found");
        memset(presence, 0, sizeof(presence));
    }
    ESP_LOGI(TAG, "game scan: %u/%u found in %lld ms", (unsigned)found,
             (unsigned)game_catalog_count, (esp_timer_get_time() - scan_us) / 1000);

    int game = -1;
#if CONFIG_BEHOLDER_RESUME_ON_BOOT
    if (sd_mounted) game = resume_game(presence);
#endif
    if (game < 0) {
        const int64_t remaining_us =
            (int64_t)CONFIG_BEHOLDER_SPLASH_MIN_MS * 1000 - (esp_timer_get_time() - splash_us);
        if (remaining_us > 0) vTaskDelay(pdMS_TO_TICKS(remaining_us / 1000));
        game = (int)boot_screen_select(presence);
    }
    boot_screen_release();

    ESP_LOGI(TAG, "starting ScummVM; free internal=%u psram=%u",
             (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL),
             (unsigned)heap_caps_get_free_size(MALLOC_CAP_SPIRAM));
    err = scummvm_backend_start(game_catalog[game].id, presence[game].path);
    ESP_LOGI(TAG, "ScummVM task start: %s", esp_err_to_name(err));
}
