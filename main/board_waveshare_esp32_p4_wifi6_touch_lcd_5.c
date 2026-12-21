// SPDX-License-Identifier: GPL-3.0-or-later
/* Waveshare ESP32-P4-WIFI6-Touch-LCD-5: HX8394 720x1280 portrait MIPI-DSI panel
 * presented as a 1280x720 landscape surface. The backend composes into a
 * landscape PSRAM shadow per DPI frame buffer; only the rectangles the
 * presenter wrote are rotated into the paired portrait frame buffer. Pins and
 * timings follow the vendor BSP/examples (see docs/build.md). */
#include "board.h"
#include "board_display.h"
#include "board_waveshare_esp32_p4_wifi6_touch_lcd_5.h"
#include "panel_rotate.h"
#include "sdkconfig.h"
#ifdef CONFIG_BEHOLDER_BATTERY_STATUS
#include "battery_indicator.h"
#include "board_waveshare_esp32_p4_wifi6_touch_lcd_5_battery.h"
#endif

#include <string.h>

#include "driver/gpio.h"
#include "esp_attr.h"
#include "esp_cache.h"
#include "esp_heap_caps.h"
#include "esp_lcd_hx8394.h"
#include "esp_lcd_mipi_dsi.h"
#include "esp_lcd_panel_ops.h"
#include "esp_ldo_regulator.h"
#include "esp_log.h"
#include "esp_system.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"

enum {
    WIDTH = WAVESHARE_P4_LOGICAL_WIDTH,
    HEIGHT = WAVESHARE_P4_LOGICAL_HEIGHT,
    PANEL_WIDTH = 720,
    PANEL_HEIGHT = 1280,
    LCD_RESET_GPIO = 27,
    LCD_BACKLIGHT_GPIO = 26,
    DSI_PHY_LDO_CHANNEL = 3,
    DSI_PHY_LDO_MV = 2500,
};
enum { PRESENT_LOG_INTERVAL_US = 10 * 1000 * 1000 };
static const char *TAG = "waveshare-p4-display";
static esp_lcd_panel_handle_t panel;
static uint16_t *framebuffers[2];
static uint16_t *shadows[2];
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
/* Composition state for board_display_present(); guarded by render_lock. */
static display_present_t *presenter;
static int64_t present_window_started_us;
static uint64_t rotate_us_total;
static uint32_t rotate_us_max;
static uint64_t rotated_pixels_total;
#ifdef CONFIG_BEHOLDER_BATTERY_STATUS
static battery_indicator_buffer_t battery_buffers[2];
static battery_level_t battery_presented = BATTERY_UNKNOWN;
static bool battery_visible;
static bool battery_shown;
#endif
static volatile board_status_mode_t status_mode = BOARD_STATUS_SHOW;
#ifdef CONFIG_BEHOLDER_BATTERY_STATUS
static bool battery_show(battery_level_t level)
{
    const board_status_mode_t mode = status_mode;
    return mode == BOARD_STATUS_SHOW || (mode == BOARD_STATUS_WHEN_KNOWN && level != BATTERY_UNKNOWN);
}
#endif

/* Runs with cache disabled (CONFIG_LCD_DSI_ISR_CACHE_SAFE): keep it in IRAM and
 * touch only internal RAM. */
static bool IRAM_ATTR on_frame_buf_complete(esp_lcd_panel_handle_t handle,
                                            esp_lcd_dpi_panel_event_data_t *event_data,
                                            void *user_ctx)
{
    (void)handle;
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

static bool wait_for_frames(uint32_t since, uint32_t count, TickType_t timeout)
{
    TickType_t started = xTaskGetTickCount();
    while (frame_complete_count - since < count) {
        TickType_t elapsed = xTaskGetTickCount() - started;
        if (elapsed >= timeout) {
            return false;
        }
        xSemaphoreTake(frame_complete, timeout - elapsed);
    }
    return true;
}

static bool wait_for_pending_swap(TickType_t timeout)
{
    /* IDF re-arms DMA with the selected buffer before reporting completion
     * of the previous one. Let the first splash transfer finish in the dark. */
    const bool complete = wait_for_frames(pending_completion_count, backlight_on ? 1 : 2, timeout);
    return resolve_pending_swap() && complete;
}

static void *alloc_psram(size_t size)
{
    return heap_caps_aligned_calloc(64, 1, size, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
}

/* esp_restart() stops the DMA feeding the panel. Hide it before that happens
 * and latch only the backlight pad through the software reset. */
static void display_shutdown(void)
{
    esp_err_t err = gpio_set_level(LCD_BACKLIGHT_GPIO, 0);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "backlight off before restart failed: %s", esp_err_to_name(err));
    } else if ((err = gpio_hold_en(LCD_BACKLIGHT_GPIO)) != ESP_OK) {
        ESP_LOGW(TAG, "backlight hold failed: %s", esp_err_to_name(err));
    }
    if (!display_ready) {
        return;
    }

    /* The HX8394 driver queues DCS Display Off. Keep valid video flowing
     * through the current frame and one whole frame before IDF stops DMA. */
    err = esp_lcd_panel_disp_on_off(panel, false);
    if (err != ESP_OK) {
        ESP_LOGW(TAG, "panel off before restart failed: %s", esp_err_to_name(err));
    }
    if (!wait_for_frames(frame_complete_count, 2, pdMS_TO_TICKS(100))) {
        ESP_LOGW(TAG, "frame-sync timeout during display shutdown; restarting");
    }
}

static esp_err_t backlight_init(void)
{
    /* Preload low before enabling output or releasing a previous hold. */
    const gpio_config_t backlight = {.pin_bit_mask = 1ULL << LCD_BACKLIGHT_GPIO,
                                     .mode = GPIO_MODE_OUTPUT};
    esp_err_t err = gpio_set_level(LCD_BACKLIGHT_GPIO, 0);
    if (err != ESP_OK || (err = gpio_config(&backlight)) != ESP_OK ||
        (err = gpio_hold_dis(LCD_BACKLIGHT_GPIO)) != ESP_OK) {
        return err;
    }
    err = esp_register_shutdown_handler(display_shutdown);
    if (err != ESP_OK) {
        ESP_LOGW(TAG, "cannot blank backlight on restart: %s", esp_err_to_name(err));
    }
    return ESP_OK;
}

esp_err_t board_display_init(void)
{
    esp_err_t err = backlight_init();
    if (err != ESP_OK) {
        return err;
    }
    screen_lock = xSemaphoreCreateMutex();
    snapshot_lock = xSemaphoreCreateMutex();
    render_lock = xSemaphoreCreateMutex();
    frame_complete = xSemaphoreCreateBinary();
    if (!screen_lock || !snapshot_lock || !render_lock || !frame_complete) {
        return ESP_ERR_NO_MEM;
    }
    presenter = heap_caps_calloc(1, sizeof(*presenter), MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    if (!presenter || !display_present_init(presenter, WIDTH, HEIGHT)) {
        return ESP_ERR_NO_MEM;
    }
    const size_t frame_bytes = (size_t)WIDTH * HEIGHT * sizeof(uint16_t);
    for (unsigned i = 0; i < 2; ++i) {
        if (!(shadows[i] = alloc_psram(frame_bytes))) {
            return ESP_ERR_NO_MEM;
        }
    }

    static esp_ldo_channel_handle_t phy_power;
    const esp_ldo_channel_config_t ldo = {
        .chan_id = DSI_PHY_LDO_CHANNEL, .voltage_mv = DSI_PHY_LDO_MV,
    };
    if ((err = esp_ldo_acquire_channel(&ldo, &phy_power)) != ESP_OK) {
        return err;
    }
    esp_lcd_dsi_bus_handle_t bus;
    const esp_lcd_dsi_bus_config_t bus_config = HX8394_PANEL_BUS_DSI_2CH_CONFIG();
    if ((err = esp_lcd_new_dsi_bus(&bus_config, &bus)) != ESP_OK) {
        return err;
    }
    esp_lcd_panel_io_handle_t io;
    const esp_lcd_dbi_io_config_t dbi_config = HX8394_PANEL_IO_DBI_CONFIG();
    if ((err = esp_lcd_new_panel_io_dbi(bus, &dbi_config, &io)) != ESP_OK) {
        return err;
    }
    esp_lcd_dpi_panel_config_t dpi_config =
        HX8394_720_1280_PANEL_30HZ_DPI_CONFIG(LCD_COLOR_PIXEL_FORMAT_RGB565);
    dpi_config.num_fbs = 2;
    hx8394_vendor_config_t vendor_config = {
        .mipi_config = {.dsi_bus = bus, .dpi_config = &dpi_config, .lane_num = 2},
    };
    const esp_lcd_panel_dev_config_t dev_config = {
        .bits_per_pixel = 16,
        .rgb_ele_order = LCD_RGB_ELEMENT_ORDER_RGB,
        .reset_gpio_num = LCD_RESET_GPIO,
        .vendor_config = &vendor_config,
        .flags.reset_active_high = 1,
    };
    if ((err = esp_lcd_new_panel_hx8394(io, &dev_config, &panel)) != ESP_OK) {
        return err;
    }
    const esp_lcd_dpi_panel_event_callbacks_t callbacks = {
        .on_frame_buf_complete = on_frame_buf_complete,
    };
    if ((err = esp_lcd_dpi_panel_register_event_callbacks(panel, &callbacks, NULL)) != ESP_OK ||
        (err = esp_lcd_panel_reset(panel)) != ESP_OK ||
        (err = esp_lcd_panel_init(panel)) != ESP_OK ||
        (err = esp_lcd_dpi_panel_get_frame_buffer(panel, 2, (void **)&framebuffers[0],
                                                  (void **)&framebuffers[1])) != ESP_OK) {
        return err;
    }

    /* Scan out black, matching the zeroed shadows used for screenshots, until
     * the first successful board_display_present() shows the boot splash. */
    const size_t panel_bytes = (size_t)PANEL_WIDTH * PANEL_HEIGHT * sizeof(uint16_t);
    memset(framebuffers[1], 0, panel_bytes);
    if ((err = esp_cache_msync(framebuffers[1], panel_bytes, ESP_CACHE_MSYNC_FLAG_DIR_C2M)) != ESP_OK) {
        return err;
    }
    memset(framebuffers[0], 0, panel_bytes);
    displayed_framebuffer = 0;
    err = esp_lcd_panel_draw_bitmap(panel, 0, 0, PANEL_WIDTH, PANEL_HEIGHT, framebuffers[0]);
    display_ready = err == ESP_OK;
    if (display_ready) {
        ESP_LOGI(TAG, "HX8394 %ux%u DSI ready; logical %ux%u rotation=%u fb=%p,%p",
                 PANEL_WIDTH, PANEL_HEIGHT, WIDTH, HEIGHT,
                 (unsigned)WAVESHARE_P4_PANEL_ROTATION * 90,
                 framebuffers[0], framebuffers[1]);
#ifdef CONFIG_BEHOLDER_BATTERY_STATUS
        const esp_err_t battery_err = waveshare_battery_start();
        if (battery_err != ESP_OK) {
            ESP_LOGE(TAG, "battery sensor init failed: %s; showing unknown",
                     esp_err_to_name(battery_err));
        }
#endif
    }
    return err;
}

bool board_screen_acquire(protocol_screen_t *screen, uint32_t *lock_duration_us)
{
    if (!screen || !lock_duration_us || !display_ready ||
        xSemaphoreTake(snapshot_lock, pdMS_TO_TICKS(1000)) != pdTRUE) {
        return false;
    }
    *lock_duration_us = 0;
    const size_t size = (size_t)WIDTH * HEIGHT * sizeof(uint16_t);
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
    /* The shadow paired with the scanned-out buffer is the logical image. */
    memcpy(screen_snapshot, shadows[displayed_framebuffer], size);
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

/* Returns the target buffer index with render_lock held. */
static esp_err_t screen_begin_render(unsigned *target)
{
    if (!target || !display_ready) {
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
        *target = displayed_framebuffer ^ 1;
    } else if (!frame_sync_warning_logged) {
        ESP_LOGW(TAG, "render skipped: framebuffer ownership is uncertain; displayed=%u target=%u callbacks=%u",
                 displayed_framebuffer, pending_framebuffer, (unsigned)frame_complete_count);
        frame_sync_warning_logged = true;
    }
    xSemaphoreGive(screen_lock);
    if (!available) {
        xSemaphoreGive(render_lock);
        return swap_uncertain ? ESP_ERR_INVALID_STATE : ESP_ERR_TIMEOUT;
    }
    return ESP_OK;
}

static void rotate_rects(unsigned target, const panel_rect_t *rects, size_t count,
                         int *row_start, int *row_end)
{
    const int64_t started = esp_timer_get_time();
    uint32_t pixels = 0;
    for (size_t i = 0; i < count; ++i) {
        panel_rotate_copy(WAVESHARE_P4_PANEL_ROTATION, WIDTH, HEIGHT, shadows[target],
                          framebuffers[target], rects[i]);
        const panel_rect_t p = panel_rotate_rect(WAVESHARE_P4_PANEL_ROTATION, WIDTH, HEIGHT,
                                                 rects[i]);
        if (p.w > 0 && p.h > 0) {
            if (p.y < *row_start) *row_start = p.y;
            if (p.y + p.h > *row_end) *row_end = p.y + p.h;
            pixels += (uint32_t)p.w * p.h;
        }
    }
    const uint32_t elapsed = (uint32_t)(esp_timer_get_time() - started);
    rotate_us_total += elapsed;
    if (elapsed > rotate_us_max) rotate_us_max = elapsed;
    rotated_pixels_total += pixels;
}

/* Flush rows [row_start,row_end) of `target` and queue it for scan-out.
 * Releases render_lock. */
static esp_err_t screen_present(unsigned target, int row_start, int row_end)
{
    if (xSemaphoreTake(screen_lock, portMAX_DELAY) != pdTRUE) {
        xSemaphoreGive(render_lock);
        return ESP_ERR_TIMEOUT;
    }
    if (!resolve_pending_swap() || target != (displayed_framebuffer ^ 1)) {
        display_present_invalidate(presenter);
        xSemaphoreGive(screen_lock);
        xSemaphoreGive(render_lock);
        return swap_uncertain ? ESP_ERR_INVALID_STATE : ESP_ERR_TIMEOUT;
    }
    if (row_start >= row_end) {
        /* Nothing changed; a one-row flush still selects the buffer. */
        row_start = 0;
        row_end = 1;
    }
    pending_framebuffer = target;
    esp_err_t err = esp_lcd_panel_draw_bitmap(panel, 0, row_start, PANEL_WIDTH, row_end,
                                               framebuffers[target] + row_start * PANEL_WIDTH);
    if (err == ESP_OK) {
        swap_pending = true;
        pending_completion_count = frame_complete_count;
        if (wait_for_pending_swap(pdMS_TO_TICKS(100))) {
            ++presented_frame_count;
        } else {
            ++frame_sync_timeout_count;
            if (!frame_sync_warning_logged) {
                ESP_LOGW(TAG, "frame-sync timeout; update skipped and both buffers retained (displayed=%u target=%u callbacks=%u timeouts=%u)",
                         displayed_framebuffer, pending_framebuffer,
                         (unsigned)frame_complete_count, (unsigned)frame_sync_timeout_count);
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
    unsigned target;
    if (screen_begin_render(&target) != ESP_OK) {
        return;
    }
    uint16_t *pixels = shadows[target];
    memcpy(pixels, shadows[displayed_framebuffer], (size_t)WIDTH * HEIGHT * sizeof(*pixels));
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
    int row_start = PANEL_HEIGHT, row_end = 0;
    const panel_rect_t full = {0, 0, WIDTH, HEIGHT};
    rotate_rects(target, &full, 1, &row_start, &row_end);
    esp_err_t err = screen_present(target, row_start, row_end);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "input display update failed: %s", esp_err_to_name(err));
    }
}

void board_display_size(int *width, int *height)
{
    *width = WIDTH;
    *height = HEIGHT;
}

panel_rect_t board_display_placement(int src_width, int src_height)
{
    return panel_fit_rect(WIDTH, HEIGHT, src_width, src_height);
}

bool board_display_needs_present(void)
{
#ifdef CONFIG_BEHOLDER_BATTERY_STATUS
    const battery_level_t level = waveshare_battery_level();
    const bool show = battery_show(level);
    return battery_visible && (show != battery_shown || (show && level != battery_presented));
#else
    return false;
#endif
}

void board_display_set_status_mode(board_status_mode_t mode)
{
    status_mode = mode;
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
                  "rotate_avg_us=%u rotate_max_us=%u present_avg_us=%u present_max_us=%u "
                  "px_per_frame=%u rotated_px_per_frame=%u damage_px_per_frame=%u "
                  "presented=%u callbacks=%u timeouts=%u",
             (unsigned)((now - present_window_started_us) / 1000), (unsigned)s.frames,
             (unsigned)s.full_redraws, (unsigned)(s.compose_us / frames),
             (unsigned)s.max_compose_us, (unsigned)(rotate_us_total / frames),
             (unsigned)rotate_us_max, (unsigned)(s.present_us / frames),
             (unsigned)s.max_present_us, (unsigned)(s.pixels_written / frames),
             (unsigned)(rotated_pixels_total / frames), (unsigned)(s.damage_pixels / frames),
             (unsigned)presented_frame_count, (unsigned)frame_complete_count,
             (unsigned)frame_sync_timeout_count);
    rotate_us_total = 0;
    rotate_us_max = 0;
    rotated_pixels_total = 0;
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
    unsigned target;
    esp_err_t err = screen_begin_render(&target);
    if (err != ESP_OK) {
        return err;
    }
    const int64_t started = esp_timer_get_time();
    if (!display_present_compose(presenter, target, shadows[target], src,
                                 board_display_placement(src->width, src->height),
                                 damage, damage_count)) {
        xSemaphoreGive(render_lock);
        return ESP_ERR_INVALID_ARG;
    }
    int row_start = PANEL_HEIGHT, row_end = 0;
    rotate_rects(target, presenter->written, presenter->written_count, &row_start, &row_end);
#ifdef CONFIG_BEHOLDER_BATTERY_STATUS
    const panel_rect_t placement = src->pixels && src->format != SCANOUT_BLANK
        ? board_display_placement(src->width, src->height) : (panel_rect_t){0};
    const battery_level_t battery_level = waveshare_battery_level();
    const bool battery_wanted = battery_show(battery_level);
    const panel_rect_t icon = battery_indicator_compose(
        &battery_buffers[target], shadows[target], WIDTH, HEIGHT, placement,
        battery_level, battery_wanted, presenter->written, presenter->written_count);
    if (icon.w) rotate_rects(target, &icon, 1, &row_start, &row_end);
#endif
    const int64_t composed = esp_timer_get_time();
    err = screen_present(target, row_start, row_end);
    const int64_t finished = esp_timer_get_time();
    if (err == ESP_OK && !backlight_on) {
        err = gpio_set_level(LCD_BACKLIGHT_GPIO, 1);
        backlight_on = err == ESP_OK;
        ESP_LOGI(TAG, "backlight on after first frame: %s", esp_err_to_name(err));
    }
    if (err == ESP_OK) {
#ifdef CONFIG_BEHOLDER_BATTERY_STATUS
        battery_visible = battery_indicator_placement(WIDTH, HEIGHT, placement).w > 0;
        battery_presented = battery_level;
        battery_shown = battery_wanted;
#endif
        display_present_record_time(presenter, (uint32_t)(composed - started),
                                    (uint32_t)(finished - started));
        log_present_stats(finished);
    }
    return err;
}
