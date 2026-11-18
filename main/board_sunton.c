// SPDX-License-Identifier: GPL-3.0-or-later
#include "board_sunton.h"

#include "driver/gpio.h"
#include "esp_lcd_panel_ops.h"
#include "esp_lcd_panel_rgb.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"

enum { WIDTH = 800, HEIGHT = 480 };
static esp_lcd_panel_handle_t panel;
static uint16_t *framebuffer;
static SemaphoreHandle_t screen_lock;
static bool display_ready;

esp_err_t sunton_display_init(void)
{
    screen_lock = xSemaphoreCreateMutex();
    if (!screen_lock) {
        return ESP_ERR_NO_MEM;
    }
    esp_lcd_rgb_panel_config_t config = {
        .clk_src = LCD_CLK_SRC_DEFAULT,
        .timings = {
            .pclk_hz = 13000000, .h_res = WIDTH, .v_res = HEIGHT,
            .hsync_pulse_width = 4, .hsync_back_porch = 8, .hsync_front_porch = 4,
            .vsync_pulse_width = 4, .vsync_back_porch = 8, .vsync_front_porch = 4,
            .flags.pclk_active_neg = true,
        },
        .data_width = 16,
        .num_fbs = 1,
        .bounce_buffer_size_px = 20 * WIDTH,
        .dma_burst_size = 64,
        .hsync_gpio_num = 39, .vsync_gpio_num = 41, .de_gpio_num = 40,
        .pclk_gpio_num = 42, .disp_gpio_num = -1,
        .data_gpio_nums = {8, 3, 46, 9, 1, 5, 6, 7, 15, 16, 4, 45, 48, 47, 21, 14},
        .flags.fb_in_psram = true,
    };
    esp_err_t err = esp_lcd_new_rgb_panel(&config, &panel);
    if (err != ESP_OK) {
        return err;
    }
    if ((err = esp_lcd_panel_reset(panel)) != ESP_OK ||
        (err = esp_lcd_panel_init(panel)) != ESP_OK ||
        (err = esp_lcd_rgb_panel_get_frame_buffer(panel, 1, (void **)&framebuffer)) != ESP_OK) {
        return err;
    }
    static const uint16_t colors[] = {0xffff, 0xffe0, 0x07ff, 0x07e0, 0xf81f, 0xf800, 0x001f, 0};
    for (unsigned y = 0; y < HEIGHT; ++y) {
        for (unsigned x = 0; x < WIDTH; ++x) {
            framebuffer[y * WIDTH + x] = colors[x / 100];
        }
    }
    if ((err = esp_lcd_panel_draw_bitmap(panel, 0, 0, WIDTH, HEIGHT, framebuffer)) != ESP_OK) {
        return err;
    }
    gpio_config_t backlight = {.pin_bit_mask = 1ULL << 2, .mode = GPIO_MODE_OUTPUT};
    if ((err = gpio_config(&backlight)) != ESP_OK) {
        return err;
    }
    err = gpio_set_level(2, 1);
    display_ready = err == ESP_OK;
    return err;
}

bool sunton_screen_acquire(protocol_screen_t *screen)
{
    if (!display_ready || xSemaphoreTake(screen_lock, pdMS_TO_TICKS(1000)) != pdTRUE) {
        return false;
    }
    *screen = (protocol_screen_t){WIDTH, HEIGHT, (const uint8_t *)framebuffer};
    return true;
}

void sunton_screen_release(void)
{
    xSemaphoreGive(screen_lock);
}

esp_err_t sunton_screen_present(const uint16_t *pixels)
{
    if (!pixels || !display_ready) {
        return ESP_ERR_INVALID_STATE;
    }
    if (xSemaphoreTake(screen_lock, portMAX_DELAY) != pdTRUE) {
        return ESP_ERR_TIMEOUT;
    }
    if (pixels != framebuffer) {
        memcpy(framebuffer, pixels, WIDTH * HEIGHT * sizeof(*pixels));
    }
    esp_err_t err = esp_lcd_panel_draw_bitmap(panel, 0, 0, WIDTH, HEIGHT, framebuffer);
    xSemaphoreGive(screen_lock);
    return err;
}

void sunton_input_visualize(uint8_t opcode, const uint8_t *payload, size_t length)
{
    if (!display_ready || xSemaphoreTake(screen_lock, portMAX_DELAY) != pdTRUE) {
        return;
    }
    unsigned x = 0, y = 0;
    if (opcode == 0x20 && length == 5) {
        x = payload[1] | (unsigned)payload[2] << 8;
        y = payload[3] | (unsigned)payload[4] << 8;
    } else {
        x = opcode == 0x21 ? 10 : 30;
        y = 10;
    }
    for (unsigned yy = y; yy < y + 10 && yy < HEIGHT; ++yy) {
        for (unsigned xx = x; xx < x + 10 && xx < WIDTH; ++xx) {
            framebuffer[yy * WIDTH + xx] ^= 0xffff;
        }
    }
    esp_err_t err = esp_lcd_panel_draw_bitmap(panel, 0, 0, WIDTH, HEIGHT, framebuffer);
    xSemaphoreGive(screen_lock);
    if (err != ESP_OK) {
        ESP_LOGE("sunton-display", "input display update failed: %s", esp_err_to_name(err));
    }
}
