// SPDX-License-Identifier: GPL-3.0-or-later
#include "reset_history.h"

#include "sdkconfig.h"

#if CONFIG_BEHOLDER_RESET_HISTORY
#include <stdbool.h>
#include <stdint.h>

#include "esp_log.h"
#include "esp_rom_sys.h"
#include "esp_system.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include "nvs.h"
#include "nvs_flash.h"

enum { HISTORY_LEN = 8, HISTORY_VERSION = 1, ALIVE_MS = 60000 };

typedef struct {
    uint32_t seq;
    uint8_t reason;     /* esp_reset_reason_t */
    uint8_t rom_reason; /* soc_reset_reason_t for core 0 */
    uint8_t alive;      /* 1 once this boot ran ALIVE_MS */
    uint8_t reserved;
} entry_t;

typedef struct {
    uint32_t version;
    uint32_t next_seq;
    entry_t entries[HISTORY_LEN];
} history_t;

static const char *TAG = "reset-history";
static history_t s_history;
static SemaphoreHandle_t s_lock;
static bool s_ready;

static const char *reason_name(unsigned reason)
{
    switch (reason) {
    case ESP_RST_POWERON: return "POWERON";
    case ESP_RST_EXT: return "EXT";
    case ESP_RST_SW: return "SW";
    case ESP_RST_PANIC: return "PANIC";
    case ESP_RST_INT_WDT: return "INT_WDT";
    case ESP_RST_TASK_WDT: return "TASK_WDT";
    case ESP_RST_WDT: return "WDT";
    case ESP_RST_DEEPSLEEP: return "DEEPSLEEP";
    case ESP_RST_BROWNOUT: return "BROWNOUT";
    case ESP_RST_SDIO: return "SDIO";
    case ESP_RST_USB: return "USB";
    case ESP_RST_JTAG: return "JTAG";
    case ESP_RST_EFUSE: return "EFUSE";
    case ESP_RST_PWR_GLITCH: return "PWR_GLITCH";
    case ESP_RST_CPU_LOCKUP: return "CPU_LOCKUP";
    default: return "UNKNOWN";
    }
}

static bool save(void)
{
    nvs_handle_t nvs;
    esp_err_t err = nvs_open("resethist", NVS_READWRITE, &nvs);
    if (err == ESP_OK) {
        err = nvs_set_blob(nvs, "ring", &s_history, sizeof(s_history));
        if (err == ESP_OK) err = nvs_commit(nvs);
        nvs_close(nvs);
    }
    if (err != ESP_OK) ESP_LOGE(TAG, "save failed: %s", esp_err_to_name(err));
    return err == ESP_OK;
}

static void alive_task(void *arg)
{
    (void)arg;
    vTaskDelay(pdMS_TO_TICKS(ALIVE_MS));
    xSemaphoreTake(s_lock, portMAX_DELAY);
    s_history.entries[(s_history.next_seq - 1) % HISTORY_LEN].alive = 1;
    if (save()) ESP_LOGI(TAG, "boot seq=%u survived %u s", (unsigned)(s_history.next_seq - 1),
                         ALIVE_MS / 1000);
    xSemaphoreGive(s_lock);
    vTaskDelete(NULL);
}

void reset_history_record(void)
{
    const unsigned reason = esp_reset_reason();
    const unsigned rom = esp_rom_get_reset_reason(0);
    ESP_LOGI(TAG, "this boot: reason=%s(%u) rom_reason=%u", reason_name(reason), reason, rom);
    /* Never erase on error: an unexpected NVS layout is reported, not repaired. */
    esp_err_t err = nvs_flash_init();
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "NVS unavailable (%s); history disabled", esp_err_to_name(err));
        return;
    }
    nvs_handle_t nvs;
    size_t size = sizeof(s_history);
    if (nvs_open("resethist", NVS_READONLY, &nvs) == ESP_OK) {
        if (nvs_get_blob(nvs, "ring", &s_history, &size) != ESP_OK ||
            size != sizeof(s_history) || s_history.version != HISTORY_VERSION) {
            s_history = (history_t){0};
        }
        nvs_close(nvs);
    }
    s_history.version = HISTORY_VERSION;
    s_history.entries[s_history.next_seq % HISTORY_LEN] = (entry_t){
        .seq = s_history.next_seq, .reason = (uint8_t)reason, .rom_reason = (uint8_t)rom};
    s_history.next_seq++;
    s_lock = xSemaphoreCreateMutex();
    if (!s_lock || !save()) return;
    s_ready = true;
    if (xTaskCreate(alive_task, "reset_hist", 3072, NULL, 1, NULL) != pdPASS) {
        ESP_LOGE(TAG, "alive marker task not started");
    }
    reset_history_log();
}

void reset_history_log(void)
{
    if (!s_ready) {
        ESP_LOGW(TAG, "no history available");
        return;
    }
    xSemaphoreTake(s_lock, portMAX_DELAY);
    const uint32_t next = s_history.next_seq;
    const uint32_t first = next > HISTORY_LEN ? next - HISTORY_LEN : 0;
    for (uint32_t seq = first; seq < next; ++seq) {
        const entry_t *e = &s_history.entries[seq % HISTORY_LEN];
        ESP_LOGI(TAG, "seq=%u reason=%s(%u) rom_reason=%u alive_60s=%u%s",
                 (unsigned)e->seq, reason_name(e->reason), e->reason, e->rom_reason,
                 e->alive, seq + 1 == next ? " current" : "");
    }
    xSemaphoreGive(s_lock);
}
#else
void reset_history_record(void) {}
void reset_history_log(void) {}
#endif
