// SPDX-License-Identifier: GPL-3.0-or-later
#include "board_sunton.h"

#include "device_input.h"
#include "driver/gpio.h"
#include "driver/i2c_master.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "touch_gesture.h"

static const char *TAG = "sunton-touch";
static i2c_master_dev_handle_t touch;

static esp_err_t read_register(uint16_t reg, uint8_t *data, size_t length)
{
    uint8_t address[] = {reg >> 8, reg};
    return i2c_master_transmit_receive(touch, address, sizeof(address), data, length, 100);
}

static esp_err_t clear_status(void)
{
    const uint8_t command[] = {0x81, 0x4e, 0};
    return i2c_master_transmit(touch, command, sizeof(command), 100);
}

static void touch_task(void *arg)
{
    (void)arg;
    touch_gesture_t gesture = {0};
    touch_contact_t contacts[5] = {0};
    unsigned contact_count = 0;
    uint32_t first_contact_ms = 0;
    unsigned errors = 0;
    for (;;) {
        uint8_t status;
        esp_err_t err = read_register(0x814e, &status, 1);
        if (err == ESP_OK && (status & 0x80)) {
            unsigned count = status & 0x0f;
            if (count > 5) {
                ESP_LOGW(TAG, "invalid touch count %u", count);
            } else {
                uint8_t points[5 * 8];
                err = count ? read_register(0x814f, points, count * 8) : ESP_OK;
                if (err == ESP_OK) {
                    bool valid = true;
                    touch_contact_t next[5];
                    for (unsigned i = 0; i < count; ++i) {
                        const uint8_t *p = points + i * 8;
                        next[i] = (touch_contact_t){p[0], p[1] | (unsigned)p[2] << 8,
                                                        p[3] | (unsigned)p[4] << 8};
                        if (next[i].x >= 800 || next[i].y >= 480) valid = false;
                        for (unsigned j = 0; j < i; ++j) {
                            if (next[j].id == next[i].id) valid = false;
                        }
                    }
                    if (valid) {
                        uint32_t now_ms = (uint32_t)(esp_timer_get_time() / 1000);
                        // Log the first-to-second contact gap to tune TOUCH_CHORD_MS.
                        if (!contact_count && count) {
                            first_contact_ms = now_ms;
                        } else if (contact_count == 1 && count >= 2) {
                            ESP_LOGI(TAG, "touch chord gap_ms=%u",
                                     (unsigned)(now_ms - first_contact_ms));
                        }
                        for (unsigned i = 0; i < count; ++i) contacts[i] = next[i];
                        contact_count = count;
                    } else {
                        ESP_LOGW(TAG, "invalid touch contacts");
                    }
                }
            }
            esp_err_t clear_err = clear_status();
            if (err == ESP_OK) {
                err = clear_err;
            }
        }
        if (err != ESP_OK) {
            if (++errors == 1 || errors % 100 == 0) {
                ESP_LOGW(TAG, "touch polling failed: %s (%u)", esp_err_to_name(err), errors);
            }
        } else {
            errors = 0;
        }
        touch_mouse_event_t events[2];
        size_t n = touch_gesture_update(&gesture, contacts, contact_count,
                                        (uint32_t)(esp_timer_get_time() / 1000), events);
        for (size_t i = 0; i < n; ++i) {
            touch_mouse_event_t *e = &events[i];
            uint8_t payload[] = {e->action, e->button, e->x, e->x >> 8, e->y, e->y >> 8};
            while (!device_submit_input(0x23, payload, sizeof(payload), true)) {
                ESP_LOGW(TAG, "input queue full; retrying touch event");
                vTaskDelay(pdMS_TO_TICKS(20));
            }
        }
        vTaskDelay(pdMS_TO_TICKS(20));
    }
}

esp_err_t sunton_touch_init(void)
{
    gpio_config_t reset = {.pin_bit_mask = 1ULL << 38, .mode = GPIO_MODE_OUTPUT};
    esp_err_t err = gpio_config(&reset);
    if (err != ESP_OK) {
        return err;
    }
    if ((err = gpio_set_level(38, 0)) != ESP_OK) {
        return err;
    }
    vTaskDelay(pdMS_TO_TICKS(20));
    if ((err = gpio_set_level(38, 1)) != ESP_OK) {
        return err;
    }
    vTaskDelay(pdMS_TO_TICKS(100));
    i2c_master_bus_handle_t bus;
    i2c_master_bus_config_t bus_config = {
        .i2c_port = -1, .sda_io_num = 19, .scl_io_num = 20,
        .clk_source = I2C_CLK_SRC_DEFAULT, .glitch_ignore_cnt = 7,
        .flags.enable_internal_pullup = true,
    };
    if ((err = i2c_new_master_bus(&bus_config, &bus)) != ESP_OK) {
        return err;
    }
    const uint8_t addresses[] = {0x5d, 0x14};
    for (unsigned i = 0; i < sizeof(addresses); ++i) {
        if (i2c_master_probe(bus, addresses[i], 100) != ESP_OK) {
            continue;
        }
        i2c_device_config_t config = {
            .dev_addr_length = I2C_ADDR_BIT_LEN_7,
            .device_address = addresses[i],
            .scl_speed_hz = 100000,
        };
        if ((err = i2c_master_bus_add_device(bus, &config, &touch)) != ESP_OK) {
            return err;
        }
        uint8_t id[4] = {0};
        err = read_register(0x8140, id, sizeof(id));
        if (err == ESP_OK && id[0] == '9' && id[1] == '1' && id[2] == '1') {
            ESP_LOGI(TAG, "GT911 found at 0x%02x; GPIO18 left untouched", addresses[i]);
            if (xTaskCreate(touch_task, "touch", 4096, NULL, 5, NULL) != pdPASS) {
                return ESP_ERR_NO_MEM;
            }
            return ESP_OK;
        }
        ESP_LOGW(TAG, "unexpected touch ID at 0x%02x", addresses[i]);
        i2c_master_bus_rm_device(touch);
        touch = NULL;
    }
    return ESP_ERR_NOT_FOUND;
}
