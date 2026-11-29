// SPDX-License-Identifier: GPL-3.0-or-later
#include "device_input.h"

#include <stdarg.h>
#include <stdio.h>
#include <string.h>

#include "board.h"
#include "board_display.h"
#include "driver/uart.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "zlib.h"
#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include "protocol_endpoint.h"
#include "memory_diagnostics.h"
#include "reset_history.h"

static const char *TAG = "device";

static QueueHandle_t input_queue;
static SemaphoreHandle_t serial_lock;
static struct {
    uint8_t *compressed;
    size_t compressed_capacity;
    size_t compressed_bytes;
    size_t transfer_bytes;
    size_t snapshot_bytes;
    size_t internal_before;
    size_t psram_before;
    size_t psram_after_snapshot;
    size_t psram_after_compression;
    uint32_t snapshot_lock_us;
    int64_t started;
    int64_t compression_us;
    const char *codec;
} capture;

bool device_submit_input(uint8_t opcode, const uint8_t *payload, size_t length, bool physical)
{
    if (!input_queue || length > sizeof(((device_input_event_t *)0)->payload)) {
        return false;
    }
    device_input_event_t event = {.opcode = opcode, .length = length, .physical = physical};
    memcpy(event.payload, payload, length);
    return xQueueSend(input_queue, &event, pdMS_TO_TICKS(100)) == pdTRUE;
}

bool device_poll_input(device_input_event_t *event)
{
    if (!input_queue || !event || xQueueReceive(input_queue, event, 0) != pdTRUE) {
        return false;
    }
    if ((event->opcode == 0x20 && event->length == 5) ||
        (event->opcode == 0x23 && event->length == 6)) {
        unsigned offset = event->opcode == 0x23 ? 2 : 1;
        unsigned x = event->payload[offset] | (unsigned)event->payload[offset + 1] << 8;
        unsigned y = event->payload[offset + 2] | (unsigned)event->payload[offset + 3] << 8;
        ESP_LOGI(TAG, "input source=%s touch action=%u x=%u y=%u button=%s",
                 event->physical ? "physical" : "injected", event->payload[0], x, y,
                 offset == 2 && event->payload[1] ? "right" : "left");
    } else {
        ESP_LOGI(TAG, "input source=%s opcode=0x%02x bytes=%u",
                 event->physical ? "physical" : "injected", event->opcode, event->length);
    }
    return true;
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
    capture.started = esp_timer_get_time();
    capture.internal_before = heap_caps_get_free_size(MALLOC_CAP_INTERNAL);
    capture.psram_before = heap_caps_get_free_size(MALLOC_CAP_SPIRAM);
    capture.compressed_bytes = 0;
    capture.compressed_capacity = 0;
    capture.transfer_bytes = 0;
    capture.compression_us = 0;
    capture.codec = "raw";
    if (!board_screen_acquire(screen, &capture.snapshot_lock_us)) {
        return false;
    }
    capture.snapshot_bytes = (size_t)screen->width * screen->height * 2;
    capture.transfer_bytes = capture.snapshot_bytes;
    capture.psram_after_snapshot = heap_caps_get_free_size(MALLOC_CAP_SPIRAM);
    capture.psram_after_compression = capture.psram_after_snapshot;
    return true;
}

static bool compress_screen(void *context, const uint8_t *pixels, size_t length,
                            const uint8_t **compressed, size_t *compressed_length)
{
    (void)context;
    capture.codec = "raw-fallback-no-memory";
    uLongf capacity = compressBound((uLong)length);
    capture.compressed = heap_caps_malloc(capacity, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    if (!capture.compressed) {
        return false;
    }
    capture.compressed_capacity = capacity;
    uLongf output_length = capacity;
    int64_t started = esp_timer_get_time();
    int result = compress2(capture.compressed, &output_length,
                           (const Bytef *)pixels, (uLong)length, Z_BEST_SPEED);
    capture.compression_us = esp_timer_get_time() - started;
    capture.psram_after_compression = heap_caps_get_free_size(MALLOC_CAP_SPIRAM);
    if (result != Z_OK) {
        capture.codec = "raw-fallback-compression-error";
        heap_caps_free(capture.compressed);
        capture.compressed = NULL;
        return false;
    }
    if (output_length >= length) {
        capture.codec = "raw-fallback-not-smaller";
        heap_caps_free(capture.compressed);
        capture.compressed = NULL;
        return false;
    }
    capture.codec = "zlib-rgb565";
    capture.compressed_bytes = output_length;
    capture.transfer_bytes = output_length;
    *compressed = capture.compressed;
    *compressed_length = output_length;
    return true;
}

static void release(void *context)
{
    (void)context;
    board_screen_release();
    if (capture.compressed) {
        heap_caps_free(capture.compressed);
        capture.compressed = NULL;
    }
    ESP_LOGI(TAG, "capture duration_ms=%lld snapshot_lock_us=%u codec=%s compressed_bytes=%u transfer_bytes=%u compression_ms=%lld internal_before=%u internal_after=%u psram_before=%u psram_after_snapshot=%u psram_after_compression=%u psram_after=%u snapshot_bytes=%u compression_buffer_bytes=%u",
             (long long)((esp_timer_get_time() - capture.started) / 1000),
             (unsigned)capture.snapshot_lock_us, capture.codec,
             (unsigned)capture.compressed_bytes, (unsigned)capture.transfer_bytes,
             (long long)(capture.compression_us / 1000),
             (unsigned)capture.internal_before,
             (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL),
             (unsigned)capture.psram_before, (unsigned)capture.psram_after_snapshot,
             (unsigned)capture.psram_after_compression,
             (unsigned)heap_caps_get_free_size(MALLOC_CAP_SPIRAM),
             (unsigned)capture.snapshot_bytes, (unsigned)capture.compressed_capacity);
}

static void diagnose_memory(void *context)
{
    (void)context;
    memory_checkpoint("requested");
    reset_history_log();
}

static void serial_task(void *arg)
{
    (void)arg;
    static protocol_receiver_t receiver;
    static protocol_endpoint_t endpoint = {
        .send = send_bytes, .input = submit, .acquire_screen = acquire,
        .compress_screen = compress_screen, .release_screen = release,
        .memory_diagnostics = diagnose_memory,
    };
    int input_width, input_height;
    board_display_size(&input_width, &input_height);
    endpoint.input_width = (uint16_t)input_width;
    endpoint.input_height = (uint16_t)input_height;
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
    input_queue = xQueueCreate(16, sizeof(device_input_event_t));
    if (!serial_lock || !input_queue) {
        return false;
    }
    esp_log_set_vprintf(locked_log);
    esp_err_t err = uart_driver_install(UART_NUM_0, 4096, 0, 0, NULL, 0);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "UART initialization failed: %s", esp_err_to_name(err));
        return false;
    }
    if (xTaskCreate(serial_task, "serial", 6144, NULL, 5, NULL) != pdPASS) {
        ESP_LOGE(TAG, "task creation failed");
        return false;
    }
    return true;
}
