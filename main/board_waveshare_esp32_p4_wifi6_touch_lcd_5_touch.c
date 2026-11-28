// SPDX-License-Identifier: GPL-3.0-or-later
/* GT911 on I2C SDA GPIO7 / SCL GPIO8, a bus shared with the ES8311 audio codec;
 * reset and interrupt are not connected on this board, so the controller is polled. Raw contacts are portrait panel
 * coordinates and are mapped back to the logical landscape surface. */
#include "board.h"
#include "board_waveshare_esp32_p4_wifi6_touch_lcd_5.h"

#include "device_input.h"
#include "driver/i2c_master.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "touch_gesture.h"

enum { I2C_SDA_GPIO = 7, I2C_SCL_GPIO = 8, MAX_CONTACTS = 5 };
static const char *TAG = "waveshare-p4-touch";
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
    touch_contact_t contacts[MAX_CONTACTS] = {0};
    unsigned contact_count = 0;
    unsigned errors = 0;
    for (;;) {
        uint8_t status;
        esp_err_t err = read_register(0x814e, &status, 1);
        if (err == ESP_OK && (status & 0x80)) {
            unsigned count = status & 0x0f;
            if (count > MAX_CONTACTS) {
                ESP_LOGW(TAG, "invalid touch count %u", count);
            } else {
                uint8_t points[MAX_CONTACTS * 8];
                err = count ? read_register(0x814f, points, count * 8) : ESP_OK;
                if (err == ESP_OK) {
                    bool valid = true;
                    touch_contact_t next[MAX_CONTACTS];
                    for (unsigned i = 0; i < count; ++i) {
                        const uint8_t *p = points + i * 8;
                        int x, y;
                        if (!panel_unrotate_point(WAVESHARE_P4_PANEL_ROTATION,
                                                  WAVESHARE_P4_LOGICAL_WIDTH,
                                                  WAVESHARE_P4_LOGICAL_HEIGHT,
                                                  p[1] | p[2] << 8, p[3] | p[4] << 8,
                                                  &x, &y)) {
                            valid = false;
                            continue;
                        }
                        next[i] = (touch_contact_t){p[0], (uint16_t)x, (uint16_t)y};
                        for (unsigned j = 0; j < i; ++j) {
                            if (next[j].id == next[i].id) valid = false;
                        }
                    }
                    if (valid) {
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
        touch_mouse_event_t e;
        if (touch_gesture_update(&gesture, contacts, contact_count, &e)) {
            uint8_t payload[] = {e.action, e.button, e.x, e.x >> 8, e.y, e.y >> 8};
            while (!device_submit_input(0x23, payload, sizeof(payload), true)) {
                ESP_LOGW(TAG, "input queue full; retrying touch event");
                vTaskDelay(pdMS_TO_TICKS(20));
            }
        }
        vTaskDelay(pdMS_TO_TICKS(20));
    }
}

esp_err_t waveshare_p4_i2c_bus(i2c_master_bus_handle_t *bus)
{
    static i2c_master_bus_handle_t shared;
    if (!shared) {
        const i2c_master_bus_config_t bus_config = {
            .i2c_port = -1, .sda_io_num = I2C_SDA_GPIO, .scl_io_num = I2C_SCL_GPIO,
            .clk_source = I2C_CLK_SRC_DEFAULT, .glitch_ignore_cnt = 7,
            .flags.enable_internal_pullup = true,
        };
        esp_err_t err = i2c_new_master_bus(&bus_config, &shared);
        if (err != ESP_OK) {
            shared = NULL;
            return err;
        }
    }
    *bus = shared;
    return ESP_OK;
}

esp_err_t board_touch_init(void)
{
    i2c_master_bus_handle_t bus;
    esp_err_t err = waveshare_p4_i2c_bus(&bus);
    if (err != ESP_OK) {
        return err;
    }
    const uint8_t addresses[] = {0x5d, 0x14};
    for (unsigned i = 0; i < sizeof(addresses); ++i) {
        if (i2c_master_probe(bus, addresses[i], 100) != ESP_OK) {
            continue;
        }
        const i2c_device_config_t config = {
            .dev_addr_length = I2C_ADDR_BIT_LEN_7,
            .device_address = addresses[i],
            .scl_speed_hz = 400000,
        };
        if ((err = i2c_master_bus_add_device(bus, &config, &touch)) != ESP_OK) {
            return err;
        }
        uint8_t id[4] = {0};
        uint8_t resolution[4] = {0};
        err = read_register(0x8140, id, sizeof(id));
        if (err == ESP_OK && id[0] == '9' && id[1] == '1' && id[2] == '1') {
            read_register(0x8048, resolution, sizeof(resolution));
            ESP_LOGI(TAG, "GT911 found at 0x%02x; configured %ux%u; rotation=%u", addresses[i],
                     resolution[0] | resolution[1] << 8, resolution[2] | resolution[3] << 8,
                     (unsigned)WAVESHARE_P4_PANEL_ROTATION * 90);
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
