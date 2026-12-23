// SPDX-License-Identifier: GPL-3.0-or-later
#include <errno.h>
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
#include "save_storage.h"
#include "scummvm_backend.h"

#ifndef PROJECT_SOURCE_REV
#error "PROJECT_SOURCE_REV must be supplied by the reproducible build"
#endif

static const char *TAG = "beholder";
static const char *const GAMES_ROOT = "/sdcard/games";

/* Saves live on the card (#83). Without a writable card ScummVM's savepath
 * is missing and saving reports an error; nothing falls back to flash. */
static void prepare_saves(void)
{
    if (save_storage_prepare(SAVE_STORAGE_DIR) != 0) {
        ESP_LOGE(TAG, "save folder " SAVE_STORAGE_DIR " unavailable: errno=%d; saving is off",
                 errno);
        return;
    }
    int repaired = save_storage_recover(SAVE_STORAGE_DIR);
    if (repaired) ESP_LOGW(TAG, "finished %d interrupted save write(s)", repaired);
    save_migration_t moved;
    save_migration_result_t result =
        save_storage_migrate(SAVE_STORAGE_LEGACY_SAVES, SAVE_STORAGE_LEGACY_RECORDS,
                             SAVE_STORAGE_DIR, SAVE_STORAGE_MIGRATED_MARKER, &moved);
    if (result == SAVE_MIGRATION_ALREADY_DONE) return;
    ESP_LOGI(TAG, "internal saves to card: %s; copied=%u kept=%u failed=%u",
             result == SAVE_MIGRATION_DONE ? "done" : "incomplete, retrying next boot",
             moved.copied, moved.kept, moved.failed);
}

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
    err = board_sd_mount();
    ESP_LOGI(TAG, "SD mount: %s", esp_err_to_name(err));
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

    if (sd_mounted) prepare_saves();

    game_presence_t presence[GAME_CATALOG_MAX];
    const int64_t scan_us = esp_timer_get_time();
    size_t found = 0;
    if (sd_mounted) {
        found = game_catalog_scan(GAMES_ROOT, presence);
    } else {
        ESP_LOGE(TAG, "SD mount failed; every game shows as not found");
        memset(presence, 0, sizeof(presence));
    }
    ESP_LOGI(TAG, "game scan: %u/%u found in %lld ms", (unsigned)found,
             (unsigned)game_catalog_count, (esp_timer_get_time() - scan_us) / 1000);

    /* Every boot waits at the selector: tap continues the game's last save,
     * hold starts it normally (scummvm_backend.cpp, #71). */
    const int64_t remaining_us =
        (int64_t)CONFIG_BEHOLDER_SPLASH_MIN_MS * 1000 - (esp_timer_get_time() - splash_us);
    if (remaining_us > 0) vTaskDelay(pdMS_TO_TICKS(remaining_us / 1000));
    bool continue_save = false;
    const size_t game = boot_screen_select(presence, &continue_save);
    err = boot_screen_loading(game_catalog[game].title);
    ESP_LOGI(TAG, "loading splash: %s", esp_err_to_name(err));
    boot_screen_release();

    ESP_LOGI(TAG, "starting ScummVM; free internal=%u psram=%u",
             (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL),
             (unsigned)heap_caps_get_free_size(MALLOC_CAP_SPIRAM));
    err = scummvm_backend_start(game_catalog[game].id, presence[game].path, continue_save);
    ESP_LOGI(TAG, "ScummVM task start: %s", esp_err_to_name(err));
}
