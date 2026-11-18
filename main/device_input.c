// SPDX-License-Identifier: GPL-3.0-or-later
#include "device_input.h"

#include <stdarg.h>
#include <stdio.h>
#include <string.h>

#include "board_sunton.h"
#include "driver/uart.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include "protocol_endpoint.h"

static const char *TAG = "device";
typedef struct {
    uint8_t opcode;
    uint16_t length;
    bool physical;
    uint8_t payload[256];
} input_event_t;

static QueueHandle_t input_queue;
static SemaphoreHandle_t serial_lock;
static int64_t capture_start;
static size_t capture_internal_before;
static size_t capture_psram_before;

bool device_submit_input(uint8_t opcode, const uint8_t *payload, size_t length, bool physical)
{
    if (!input_queue || length > sizeof(((input_event_t *)0)->payload)) {
        return false;
    }
    input_event_t event = {.opcode = opcode, .length = length, .physical = physical};
    memcpy(event.payload, payload, length);
    return xQueueSend(input_queue, &event, pdMS_TO_TICKS(100)) == pdTRUE;
}

static int locked_log(const char *format, va_list args)
{
    xSemaphoreTakeRecursive(serial_lock, portMAX_DELAY);
    int result = vprintf(format, args);
    xSemaphoreGiveRecursive(serial_lock);
    return result;
}

static bool send_bytes(void *context, const uint8_t *bytes, size_t length)
{
    (void)context;
    xSemaphoreTakeRecursive(serial_lock, portMAX_DELAY);
    int written = uart_write_bytes(UART_NUM_0, bytes, length);
    xSemaphoreGiveRecursive(serial_lock);
    return written == (int)length;
}

static bool submit(void *context, uint8_t opcode, const uint8_t *payload, size_t length)
{
    (void)context;
    return device_submit_input(opcode, payload, length, false);
}

static bool acquire(void *context, protocol_screen_t *screen)
{
    (void)context;
    xSemaphoreTakeRecursive(serial_lock, portMAX_DELAY);
    if (!sunton_screen_acquire(screen)) {
        xSemaphoreGiveRecursive(serial_lock);
        return false;
    }
    capture_start = esp_timer_get_time();
    capture_internal_before = heap_caps_get_free_size(MALLOC_CAP_INTERNAL);
    capture_psram_before = heap_caps_get_free_size(MALLOC_CAP_SPIRAM);
    return true;
}

static void release(void *context)
{
    (void)context;
    sunton_screen_release();
    ESP_LOGI(TAG, "capture duration_ms=%lld internal_before=%u internal_after=%u psram_before=%u psram_after=%u",
             (long long)((esp_timer_get_time() - capture_start) / 1000),
             (unsigned)capture_internal_before, (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL),
             (unsigned)capture_psram_before, (unsigned)heap_caps_get_free_size(MALLOC_CAP_SPIRAM));
    xSemaphoreGiveRecursive(serial_lock);
}

static void input_task(void *arg)
{
    (void)arg;
    input_event_t event;
    for (;;) {
        if (xQueueReceive(input_queue, &event, portMAX_DELAY) == pdTRUE) {
            sunton_input_visualize(event.opcode, event.payload, event.length);
            if (event.opcode == 0x20 && event.length == 5) {
                unsigned x = event.payload[1] | (unsigned)event.payload[2] << 8;
                unsigned y = event.payload[3] | (unsigned)event.payload[4] << 8;
                ESP_LOGI(TAG, "input source=%s touch action=%u x=%u y=%u",
                         event.physical ? "physical" : "injected", event.payload[0], x, y);
            } else {
                ESP_LOGI(TAG, "input source=%s opcode=0x%02x bytes=%u",
                         event.physical ? "physical" : "injected", event.opcode, event.length);
            }
        }
    }
}

static void serial_task(void *arg)
{
    (void)arg;
    static protocol_receiver_t receiver;
    static protocol_endpoint_t endpoint = {
        .send = send_bytes, .input = submit, .acquire_screen = acquire, .release_screen = release,
    };
    TickType_t last_byte = xTaskGetTickCount();
    for (;;) {
        uint8_t byte;
        int count = uart_read_bytes(UART_NUM_0, &byte, 1, pdMS_TO_TICKS(100));
        if (count < 0) {
            ESP_LOGE(TAG, "UART read failed");
            vTaskDelay(pdMS_TO_TICKS(1000));
            continue;
        }
        if (!count) {
            if (receiver.used && xTaskGetTickCount() - last_byte > pdMS_TO_TICKS(2000)) {
                memset(&receiver, 0, sizeof(receiver));
                ESP_LOGW(TAG, "incomplete serial frame timed out");
            }
            continue;
        }
        last_byte = xTaskGetTickCount();
        protocol_frame_t frame;
        protocol_result_t result = protocol_receive_byte(&receiver, byte, &frame);
        if (result == PROTOCOL_FRAME && !protocol_handle(&endpoint, &frame)) {
            ESP_LOGE(TAG, "serial response failed");
        } else if (result == PROTOCOL_BAD_HEADER || result == PROTOCOL_BAD_CRC) {
            ESP_LOGW(TAG, "invalid serial frame (%d)", result);
        }
    }
}

bool device_start(void)
{
    serial_lock = xSemaphoreCreateRecursiveMutex();
    input_queue = xQueueCreate(16, sizeof(input_event_t));
    if (!serial_lock || !input_queue) {
        return false;
    }
    esp_log_set_vprintf(locked_log);
    esp_err_t err = uart_driver_install(UART_NUM_0, 4096, 0, 0, NULL, 0);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "UART initialization failed: %s", esp_err_to_name(err));
        return false;
    }
    if (xTaskCreate(input_task, "input", 4096, NULL, 5, NULL) != pdPASS ||
        xTaskCreate(serial_task, "serial", 6144, NULL, 5, NULL) != pdPASS) {
        ESP_LOGE(TAG, "task creation failed");
        return false;
    }
    return true;
}
