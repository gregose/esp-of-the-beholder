// SPDX-License-Identifier: GPL-3.0-or-later
#include "board_sunton.h"

#include "device_input.h"
#include "driver/gpio.h"
#include "driver/i2c_master.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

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
    bool down = false;
    unsigned last_x = 0, last_y = 0;
    unsigned errors = 0;
    for (;;) {
        uint8_t status;
        esp_err_t err = read_register(0x814e, &status, 1);
        if (err == ESP_OK && (status & 0x80)) {
            unsigned count = status & 0x0f;
            if (count > 5) {
                ESP_LOGW(TAG, "invalid touch count %u", count);
            } else if (count) {
                uint8_t point[8];
                err = read_register(0x814f, point, sizeof(point));
                if (err == ESP_OK) {
                    unsigned x = point[1] | (unsigned)point[2] << 8;
                    unsigned y = point[3] | (unsigned)point[4] << 8;
                    if (x < 800 && y < 480) {
                        uint8_t event[] = {down ? 1 : 0, x, x >> 8, y, y >> 8};
                        if (!down || x != last_x || y != last_y) {
                            if (!device_submit_input(0x20, event, sizeof(event), true)) {
                                ESP_LOGW(TAG, "input queue full");
                            }
                        }
                        down = true;
                        last_x = x;
                        last_y = y;
                    } else {
                        ESP_LOGW(TAG, "touch coordinates outside screen: %u,%u", x, y);
                    }
                }
            } else if (down) {
                uint8_t event[] = {2, last_x, last_x >> 8, last_y, last_y >> 8};
                if (!device_submit_input(0x20, event, sizeof(event), true)) {
                    ESP_LOGW(TAG, "input queue full");
                }
                down = false;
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
