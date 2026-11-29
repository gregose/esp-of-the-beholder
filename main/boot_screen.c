// SPDX-License-Identifier: GPL-3.0-or-later
#include "boot_screen.h"

#include <string.h>

#include "board_display.h"
#include "boot_ui.h"
#include "device_input.h"
#include "esp_app_desc.h"
#include "esp_heap_caps.h"
#include "esp_idf_version.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "sdkconfig.h"

#ifndef PROJECT_SOURCE_REV
#error "PROJECT_SOURCE_REV must be supplied by the reproducible build"
#endif
#ifndef BOOT_VENDOR_DIRTY
#define BOOT_VENDOR_DIRTY 0
#endif
#ifndef BOOT_SCUMMVM_VERSION
#define BOOT_SCUMMVM_VERSION ""
#endif

static const char *TAG = "boot-ui";

/* ScummVM keycodes carried by serial key input (opcode 0x21). */
enum {
    KEY_RETURN = 13,
    KEY_SPACE = 32,
    KEY_1 = '1',
    KEY_KP_ENTER = 271,
    KEY_RIGHT = 275,
    KEY_LEFT = 276,
};

static uint16_t *canvas;
/* A hold launched while the finger (or key) is still down. */
static bool release_pending;

static bool ensure_canvas(void)
{
    if (canvas) return true;
    const size_t bytes = BOOT_UI_W * BOOT_UI_H * sizeof(uint16_t);
    canvas = heap_caps_malloc(bytes, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    if (!canvas) canvas = heap_caps_malloc(bytes, MALLOC_CAP_8BIT);
    if (!canvas) ESP_LOGE(TAG, "no memory for the %u-byte boot canvas", (unsigned)bytes);
    return canvas != NULL;
}

static esp_err_t present(void)
{
    const scanout_source_t src = {
        .format = SCANOUT_RGB565,
        .pixels = (const uint8_t *)canvas,
        .pitch = BOOT_UI_W * sizeof(uint16_t),
        .width = BOOT_UI_W,
        .height = BOOT_UI_H,
    };
    const display_rect_t all = {0, 0, BOOT_UI_W, BOOT_UI_H};
    esp_err_t err = board_display_present(&src, &all, 1);
    if (err != ESP_OK) ESP_LOGW(TAG, "present failed: %s", esp_err_to_name(err));
    return err;
}

static const boot_image_t *find_tile(const char *id)
{
    for (size_t i = 0; i < boot_tile_count; ++i) {
        if (!strcmp(boot_tiles[i].game_id, id)) return boot_tiles[i].image;
    }
    return NULL;
}

esp_err_t boot_screen_splash(void)
{
    if (!ensure_canvas()) return ESP_ERR_NO_MEM;
    char lines[BOOT_UI_INFO_LINES][BOOT_UI_LINE_MAX + 1];
    boot_ui_build_info(lines, BOARD_NAME, PROJECT_SOURCE_REV, BOOT_VENDOR_DIRTY,
                       esp_app_get_description()->date, esp_get_idf_version(),
                       BOOT_SCUMMVM_VERSION);
    boot_ui_render_splash(canvas, &boot_image_splash, lines);
    /* Battery readings take about 10 s to settle; never show a guess here. */
    board_display_set_status_mode(BOARD_STATUS_HIDE);
    for (int i = 0; i < BOOT_UI_INFO_LINES; ++i) ESP_LOGI(TAG, "splash: %s", lines[i]);
    return present();
}

esp_err_t boot_screen_loading(const char *title)
{
    if (!ensure_canvas()) return ESP_ERR_NO_MEM;
    char lines[BOOT_UI_INFO_LINES][BOOT_UI_LINE_MAX + 1];
    boot_ui_loading_info(lines, title, BOOT_SCUMMVM_VERSION);
    boot_ui_render_splash(canvas, &boot_image_splash, lines);
    board_display_set_status_mode(BOARD_STATUS_HIDE);
    esp_err_t err = present();
    /* Swallow the held finger's release so it does not reach the game. */
    device_input_event_t input;
    for (int64_t until = esp_timer_get_time() + 2000000;
         release_pending && esp_timer_get_time() < until;) {
        if (!device_poll_input(&input)) {
            vTaskDelay(pdMS_TO_TICKS(20));
            continue;
        }
        if (input.opcode == 0x21 && input.length == 3) {
            release_pending = input.payload[0] != 0;
        } else if ((input.opcode == 0x23 && input.length == 6) ||
                   (input.opcode == 0x20 && input.length == 5)) {
            release_pending = input.payload[0] != 2;
        }
    }
    release_pending = false;
    return err;
}

void boot_screen_notice(const char *line1, const char *line2)
{
    if (!ensure_canvas()) return;
    char lines[BOOT_UI_INFO_LINES][BOOT_UI_LINE_MAX + 1];
    boot_ui_notice_info(lines, line1, line2, BOOT_SCUMMVM_VERSION);
    boot_ui_render_splash(canvas, &boot_image_splash, lines);
    board_display_set_status_mode(BOARD_STATUS_HIDE);
    ESP_LOGI(TAG, "notice: %s / %s", lines[0], lines[1]);
    if (present() == ESP_OK) vTaskDelay(pdMS_TO_TICKS(2000));
    boot_screen_release();
    board_display_set_status_mode(BOARD_STATUS_SHOW);
}

static uint32_t now_ms(void)
{
    return (uint32_t)(esp_timer_get_time() / 1000);
}

/* Map a logical display point to canvas coordinates. */
static bool map_point(int panel_x, int panel_y, int *x, int *y)
{
    int width, height;
    board_display_size(&width, &height);
    const panel_rect_t dst = board_display_placement(BOOT_UI_W, BOOT_UI_H);
    return panel_map_point(&dst, width, height, BOOT_UI_W, BOOT_UI_H, panel_x, panel_y, x, y);
}

size_t boot_screen_select(const game_presence_t *presence, bool *continue_save)
{
    size_t count = game_catalog_count < BOOT_UI_SLOTS ? game_catalog_count : BOOT_UI_SLOTS;
    boot_ui_entry_t entries[BOOT_UI_SLOTS];
    int selected = 0;
    bool any = false;
    for (size_t i = 0; i < count; ++i) {
        entries[i] = (boot_ui_entry_t){
            .title = game_catalog[i].title,
            .tile = find_tile(game_catalog[i].id),
            .available = presence[i].found,
        };
        if (presence[i].found && !any) selected = (int)i;
        any |= presence[i].found;
        ESP_LOGI(TAG, "%s: %s", game_catalog[i].id,
                 presence[i].found ? presence[i].path : "not found on SD card");
    }
    if (!any) ESP_LOGW(TAG, "no supported game found under the SD card games directory");
#if CONFIG_BEHOLDER_CONTINUE_LAST_SAVE
    const char *tip = BOOT_UI_TIP_CONTINUE;
#else
    const char *tip = BOOT_UI_TIP_START; /* continuation off: both start normally */
#endif

    device_input_event_t input;
    while (device_poll_input(&input)) {
        /* Drop taps and keys queued while the splash was showing. */
    }
    boot_ui_press_t press = {0};
    unsigned press_key = 0;
    int chosen = -1;
    boot_ui_press_result_t result = BOOT_UI_PRESS_NONE;
    int shown_permille = -1;
    bool dirty = true;
    /* The battery gauge appears once its first genuine reading settles, even
     * while nobody touches the selector. */
    board_display_set_status_mode(BOARD_STATUS_WHEN_KNOWN);
    while (chosen < 0) {
        int permille;
        if (boot_ui_press_tick(&press, now_ms(), &permille) == BOOT_UI_PRESS_HOLD) {
            chosen = press.slot;
            result = BOOT_UI_PRESS_HOLD;
        }
        dirty |= permille != shown_permille || board_display_needs_present();
        if (dirty && ensure_canvas()) {
            boot_ui_render_selector(canvas, &boot_image_selector, entries, count, selected,
                                    permille, tip);
            dirty = present() != ESP_OK;
            shown_permille = permille;
        }
        if (chosen >= 0) break;
        if (!device_poll_input(&input)) {
            vTaskDelay(pdMS_TO_TICKS(20));
            continue;
        }
        int previous = selected;
        if (input.opcode == 0x21 && input.length == 3) {
            /* Keys mirror touch: Enter, Space or 1..n press the tile; releasing
             * it before the hold time continues, holding starts normally. */
            const unsigned code = input.payload[1] | (unsigned)input.payload[2] << 8;
            const bool digit = code >= KEY_1 && code < KEY_1 + count;
            const bool activate = digit || code == KEY_RETURN || code == KEY_KP_ENTER ||
                                  code == KEY_SPACE;
            if (input.payload[0]) {
                if (code == KEY_LEFT && selected > 0) --selected;
                if (code == KEY_RIGHT && selected + 1 < (int)count) ++selected;
                if (digit) selected = (int)(code - KEY_1);
                if (activate && !press.active) {
                    boot_ui_press_down(&press, selected, entries[selected].available, now_ms());
                    press_key = code;
                    if (!entries[selected].available)
                        ESP_LOGI(TAG, "%s is not on the SD card", game_catalog[selected].id);
                }
            } else if (press.active && code == press_key) {
                result = boot_ui_press_up(&press, press.slot, now_ms());
                if (result == BOOT_UI_PRESS_TAP) chosen = press.slot;
            }
        } else if ((input.opcode == 0x23 && input.length == 6 && input.payload[1] == 0) ||
                   (input.opcode == 0x20 && input.length == 5)) {
            const unsigned offset = input.opcode == 0x23 ? 2 : 1;
            const int px = input.payload[offset] | input.payload[offset + 1] << 8;
            const int py = input.payload[offset + 2] | input.payload[offset + 3] << 8;
            int x, y;
            int hit = map_point(px, py, &x, &y) ? boot_ui_hit_test(x, y, count) : -1;
            if (input.payload[0] == 0) {
                if (hit >= 0) selected = hit;
                boot_ui_press_down(&press, hit, hit >= 0 && entries[hit].available, now_ms());
                press_key = 0;
                if (hit >= 0 && !entries[hit].available)
                    ESP_LOGI(TAG, "%s is not on the SD card", game_catalog[hit].id);
            } else if (input.payload[0] == 1) {
                boot_ui_press_move(&press, hit);
            } else if (input.payload[0] == 2) {
                result = boot_ui_press_up(&press, hit, now_ms());
                if (result == BOOT_UI_PRESS_TAP) chosen = hit;
            }
        }
        dirty |= selected != previous;
    }
    *continue_save = result == BOOT_UI_PRESS_TAP;
    release_pending = result == BOOT_UI_PRESS_HOLD;
    ESP_LOGI(TAG, "selected %s at %s by %s", game_catalog[chosen].id, presence[chosen].path,
             *continue_save ? "tap (continue last save)" : "hold (start normally)");
    return (size_t)chosen;
}

void boot_screen_release(void)
{
    heap_caps_free(canvas);
    canvas = NULL;
}
