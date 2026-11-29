// SPDX-License-Identifier: GPL-3.0-or-later
#include "board.h"
#include "board_display.h"

#include <string.h>

#include "driver/gpio.h"
#include "esp_attr.h"
#include "esp_heap_caps.h"
#include "esp_lcd_panel_ops.h"
#include "esp_lcd_panel_rgb.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"

enum { WIDTH = 800, HEIGHT = 480 };
enum { PRESENT_LOG_INTERVAL_US = 10 * 1000 * 1000 };
static const char *TAG = "sunton-display";
static esp_lcd_panel_handle_t panel;
static uint16_t *framebuffers[2];
static unsigned displayed_framebuffer;
static unsigned pending_framebuffer;
static volatile uint32_t frame_complete_count;
static uint32_t pending_completion_count;
static uint32_t presented_frame_count;
static uint32_t frame_sync_timeout_count;
static SemaphoreHandle_t screen_lock;
static SemaphoreHandle_t snapshot_lock;
static SemaphoreHandle_t render_lock;
static SemaphoreHandle_t frame_complete;
static uint8_t *screen_snapshot;
static bool swap_pending;
static bool swap_uncertain;
static bool frame_sync_warning_logged;
static bool display_ready;
/* Off until the first intentional frame (#71); see board_display_init(). */
static bool backlight_on;
enum { BACKLIGHT_GPIO = 2 };
/* Composition state for board_display_present(); guarded by render_lock. */
static display_present_t *presenter;
static int64_t present_window_started_us;

static bool IRAM_ATTR on_frame_buf_complete(esp_lcd_panel_handle_t panel,
                                            const esp_lcd_rgb_panel_event_data_t *event_data,
                                            void *user_ctx)
{
    (void)panel;
    (void)event_data;
    (void)user_ctx;
    BaseType_t higher_priority_task_woken = pdFALSE;
    ++frame_complete_count;
    xSemaphoreGiveFromISR(frame_complete, &higher_priority_task_woken);
    return higher_priority_task_woken == pdTRUE;
}

static bool resolve_pending_swap(void)
{
    if (swap_uncertain) {
        return false;
    }
    if (swap_pending && frame_complete_count != pending_completion_count) {
        displayed_framebuffer = pending_framebuffer;
        swap_pending = false;
        if (frame_sync_warning_logged) {
            ESP_LOGI(TAG, "framebuffer ownership recovered; displayed=%u callbacks=%u",
                     displayed_framebuffer, (unsigned)frame_complete_count);
            frame_sync_warning_logged = false;
        }
    }
    return !swap_pending;
}

static bool wait_for_pending_swap(TickType_t timeout)
{
    TickType_t started = xTaskGetTickCount();
    while (!resolve_pending_swap()) {
        TickType_t elapsed = xTaskGetTickCount() - started;
        if (elapsed >= timeout) {
            return false;
        }
        TickType_t remaining = timeout - elapsed;
        xSemaphoreTake(frame_complete, remaining);
    }
    return true;
}

esp_err_t board_display_init(void)
{
    screen_lock = xSemaphoreCreateMutex();
    if (!screen_lock) {
        return ESP_ERR_NO_MEM;
    }
    snapshot_lock = xSemaphoreCreateMutex();
    if (!snapshot_lock) {
        return ESP_ERR_NO_MEM;
    }
    render_lock = xSemaphoreCreateMutex();
    if (!render_lock) {
        return ESP_ERR_NO_MEM;
    }
    frame_complete = xSemaphoreCreateBinary();
    if (!frame_complete) {
        return ESP_ERR_NO_MEM;
    }
    /* Lookup tables live in PSRAM to leave internal heap unchanged. */
    presenter = heap_caps_calloc(1, sizeof(*presenter), MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    if (!presenter || !display_present_init(presenter, WIDTH, HEIGHT)) {
        return ESP_ERR_NO_MEM;
    }
    /* Drive the backlight low before the panel starts scanning PSRAM, whose
     * contents are undefined at power-on. */
    gpio_config_t backlight = {.pin_bit_mask = 1ULL << BACKLIGHT_GPIO, .mode = GPIO_MODE_OUTPUT};
    esp_err_t err = gpio_set_level(BACKLIGHT_GPIO, 0);
    if (err != ESP_OK || (err = gpio_config(&backlight)) != ESP_OK ||
        (err = gpio_set_level(BACKLIGHT_GPIO, 0)) != ESP_OK) {
        return err;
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
        .num_fbs = 2,
        .bounce_buffer_size_px = 20 * WIDTH,
        .dma_burst_size = 64,
        .hsync_gpio_num = 39, .vsync_gpio_num = 41, .de_gpio_num = 40,
        .pclk_gpio_num = 42, .disp_gpio_num = -1,
        .data_gpio_nums = {8, 3, 46, 9, 1, 5, 6, 7, 15, 16, 4, 45, 48, 47, 21, 14},
        .flags.fb_in_psram = true,
    };
    err = esp_lcd_new_rgb_panel(&config, &panel);
    if (err != ESP_OK) {
        return err;
    }
    const esp_lcd_rgb_panel_event_callbacks_t callbacks = {
        .on_frame_buf_complete = on_frame_buf_complete,
    };
    if ((err = esp_lcd_rgb_panel_register_event_callbacks(panel, &callbacks, NULL)) != ESP_OK) {
        return err;
    }
    if ((err = esp_lcd_panel_reset(panel)) != ESP_OK ||
        (err = esp_lcd_panel_init(panel)) != ESP_OK ||
        (err = esp_lcd_rgb_panel_get_frame_buffer(panel, 2,
                                                   (void **)&framebuffers[0],
                                                   (void **)&framebuffers[1])) != ESP_OK) {
        return err;
    }
    /* Black until the first board_display_present() shows the boot splash,
     * which also turns the backlight on. */
    memset(framebuffers[0], 0, (size_t)WIDTH * HEIGHT * sizeof(uint16_t));
    memset(framebuffers[1], 0, (size_t)WIDTH * HEIGHT * sizeof(uint16_t));
    displayed_framebuffer = 0;
    err = esp_lcd_panel_draw_bitmap(panel, 0, 0, WIDTH, HEIGHT, framebuffers[0]);
    display_ready = err == ESP_OK;
    return err;
}

bool board_screen_acquire(protocol_screen_t *screen, uint32_t *lock_duration_us)
{
    if (!screen || !lock_duration_us || !display_ready ||
        xSemaphoreTake(snapshot_lock, pdMS_TO_TICKS(1000)) != pdTRUE) {
        return false;
    }
    *lock_duration_us = 0;
    const size_t size = WIDTH * HEIGHT * sizeof(uint16_t);
    screen_snapshot = heap_caps_malloc(size, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    if (!screen_snapshot) {
        xSemaphoreGive(snapshot_lock);
        return false;
    }
    if (xSemaphoreTake(screen_lock, pdMS_TO_TICKS(1000)) != pdTRUE) {
        heap_caps_free(screen_snapshot);
        screen_snapshot = NULL;
        xSemaphoreGive(snapshot_lock);
        return false;
    }
    int64_t lock_started = esp_timer_get_time();
    resolve_pending_swap();
    if (swap_uncertain) {
        xSemaphoreGive(screen_lock);
        heap_caps_free(screen_snapshot);
        screen_snapshot = NULL;
        xSemaphoreGive(snapshot_lock);
        return false;
    }
    memcpy(screen_snapshot, framebuffers[displayed_framebuffer], size);
    xSemaphoreGive(screen_lock);
    *lock_duration_us = (uint32_t)(esp_timer_get_time() - lock_started);
    *screen = (protocol_screen_t){WIDTH, HEIGHT, screen_snapshot};
    return true;
}

void board_screen_release(void)
{
    heap_caps_free(screen_snapshot);
    screen_snapshot = NULL;
    xSemaphoreGive(snapshot_lock);
}

static esp_err_t screen_begin_render(uint16_t **pixels)
{
    if (!pixels || !display_ready) {
        return ESP_ERR_INVALID_STATE;
    }
    if (xSemaphoreTake(render_lock, portMAX_DELAY) != pdTRUE) {
        return ESP_ERR_TIMEOUT;
    }
    if (xSemaphoreTake(screen_lock, portMAX_DELAY) != pdTRUE) {
        xSemaphoreGive(render_lock);
        return ESP_ERR_TIMEOUT;
    }
    bool available = resolve_pending_swap();
    if (available) {
        *pixels = framebuffers[displayed_framebuffer ^ 1];
    } else if (!frame_sync_warning_logged) {
        ESP_LOGW(TAG, "render skipped: framebuffer ownership is uncertain; displayed=%u target=%u callbacks=%u",
                 displayed_framebuffer, pending_framebuffer,
                 (unsigned)frame_complete_count);
        frame_sync_warning_logged = true;
    }
    xSemaphoreGive(screen_lock);
    if (!available) {
        xSemaphoreGive(render_lock);
        return swap_uncertain ? ESP_ERR_INVALID_STATE : ESP_ERR_TIMEOUT;
    }
    return ESP_OK;
}

static void screen_cancel_render(void)
{
    xSemaphoreGive(render_lock);
}

static esp_err_t screen_present(const uint16_t *pixels)
{
    if (!pixels || !display_ready) {
        if (display_ready) {
            xSemaphoreGive(render_lock);
        }
        return ESP_ERR_INVALID_STATE;
    }
    if (xSemaphoreTake(screen_lock, portMAX_DELAY) != pdTRUE) {
        xSemaphoreGive(render_lock);
        return ESP_ERR_TIMEOUT;
    }
    if (!resolve_pending_swap() || pixels != framebuffers[displayed_framebuffer ^ 1]) {
        display_present_invalidate(presenter);
        xSemaphoreGive(screen_lock);
        xSemaphoreGive(render_lock);
        return swap_uncertain ? ESP_ERR_INVALID_STATE : ESP_ERR_TIMEOUT;
    }
    pending_framebuffer = displayed_framebuffer ^ 1;
    esp_err_t err = esp_lcd_panel_draw_bitmap(panel, 0, 0, WIDTH, HEIGHT,
                                               framebuffers[pending_framebuffer]);
    if (err == ESP_OK) {
        swap_pending = true;
        pending_completion_count = frame_complete_count;
        if (wait_for_pending_swap(pdMS_TO_TICKS(100))) {
            ++presented_frame_count;
            if (presented_frame_count % 100 == 0) {
                ESP_LOGI(TAG, "presented=%u frame_callbacks=%u timeouts=%u",
                         (unsigned)presented_frame_count,
                         (unsigned)frame_complete_count,
                         (unsigned)frame_sync_timeout_count);
            }
        } else {
            ++frame_sync_timeout_count;
            if (!frame_sync_warning_logged) {
                ESP_LOGW(TAG, "frame-sync timeout; update skipped and both buffers retained (displayed=%u target=%u callbacks=%u timeouts=%u)",
                         displayed_framebuffer, pending_framebuffer,
                         (unsigned)frame_complete_count,
                         (unsigned)frame_sync_timeout_count);
                frame_sync_warning_logged = true;
            }
            display_present_invalidate(presenter);
            err = ESP_ERR_TIMEOUT;
        }
    } else {
        swap_uncertain = true;
        display_present_invalidate(presenter);
        ESP_LOGE(TAG, "framebuffer selection failed; buffer ownership is uncertain: %s",
                 esp_err_to_name(err));
    }
    xSemaphoreGive(screen_lock);
    xSemaphoreGive(render_lock);
    return err;
}

void board_input_visualize(uint8_t opcode, const uint8_t *payload, size_t length)
{
    uint16_t *pixels;
    if (screen_begin_render(&pixels) != ESP_OK) {
        return;
    }
    if (xSemaphoreTake(screen_lock, portMAX_DELAY) != pdTRUE) {
        screen_cancel_render();
        return;
    }
    resolve_pending_swap();
    if (swap_pending || swap_uncertain) {
        xSemaphoreGive(screen_lock);
        screen_cancel_render();
        return;
    }
    memcpy(pixels, framebuffers[displayed_framebuffer],
           WIDTH * HEIGHT * sizeof(*pixels));
    xSemaphoreGive(screen_lock);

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
            pixels[yy * WIDTH + xx] ^= 0xffff;
        }
    }
    /* This edit bypasses the presenter, so neither buffer matches its record. */
    display_present_invalidate(presenter);
    esp_err_t err = screen_present(pixels);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "input display update failed: %s", esp_err_to_name(err));
    }
}

void board_display_size(int *width, int *height)
{
    *width = WIDTH;
    *height = HEIGHT;
}

bool board_display_needs_present(void)
{
    return false;
}

void board_display_set_status_mode(board_status_mode_t mode)
{
    (void)mode;
}

panel_rect_t board_display_placement(int src_width, int src_height)
{
    return panel_fit_rect(WIDTH, HEIGHT, src_width, src_height);
}

static void log_present_stats(int64_t now)
{
    if (!present_window_started_us) {
        present_window_started_us = now;
        return;
    }
    if (now - present_window_started_us < PRESENT_LOG_INTERVAL_US) {
        return;
    }
    const display_present_stats_t s = display_present_take_stats(presenter);
    const uint32_t frames = s.frames ? s.frames : 1;
    ESP_LOGI(TAG, "present window_ms=%u frames=%u full=%u compose_avg_us=%u compose_max_us=%u "
                  "present_avg_us=%u present_max_us=%u px_per_frame=%u rows_per_frame=%u "
                  "conv_rows_per_frame=%u damage_px_per_frame=%u",
             (unsigned)((now - present_window_started_us) / 1000), (unsigned)s.frames,
             (unsigned)s.full_redraws, (unsigned)(s.compose_us / frames),
             (unsigned)s.max_compose_us, (unsigned)(s.present_us / frames),
             (unsigned)s.max_present_us, (unsigned)(s.pixels_written / frames),
             (unsigned)(s.rows_written / frames), (unsigned)(s.rows_converted / frames),
             (unsigned)(s.damage_pixels / frames));
    present_window_started_us = now;
}

esp_err_t board_display_present(const scanout_source_t *src, const display_rect_t *damage,
                                size_t damage_count)
{
    static const scanout_source_t blank = {.format = SCANOUT_BLANK};
    if (!presenter) {
        return ESP_ERR_INVALID_STATE;
    }
    if (!src) {
        src = &blank;
    }
    uint16_t *pixels;
    esp_err_t err = screen_begin_render(&pixels);
    if (err != ESP_OK) {
        return err;
    }
    const int64_t started = esp_timer_get_time();
    const unsigned buffer = pixels == framebuffers[0] ? 0 : 1;
    if (!display_present_compose(presenter, buffer, pixels, src,
                                 board_display_placement(src->width, src->height),
                                 damage, damage_count)) {
        screen_cancel_render();
        return ESP_ERR_INVALID_ARG;
    }
    const int64_t composed = esp_timer_get_time();
    err = screen_present(pixels);
    const int64_t finished = esp_timer_get_time();
    if (err == ESP_OK && !backlight_on) {
        const esp_err_t light = gpio_set_level(BACKLIGHT_GPIO, 1);
        backlight_on = light == ESP_OK;
        ESP_LOGI(TAG, "backlight on after first frame: %s", esp_err_to_name(light));
    }
    if (err == ESP_OK) {
        display_present_record_time(presenter, (uint32_t)(composed - started),
                                    (uint32_t)(finished - started));
        log_present_stats(finished);
    }
    return err;
}
