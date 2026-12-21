# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the Waveshare restart hook and first-frame wait with fake GPIO and DMA."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_eob_memorize_menu import extract  # noqa: E402

BOARD = Path(__file__).resolve().parents[1] / "main/board_waveshare_esp32_p4_wifi6_touch_lcd_5.c"

STUBS = r"""
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#define ESP_LOGI(...) ((void)0)
#define ESP_LOGW(...) ((void)0)
#define ESP_LOGE(...) ((void)0)
enum { LCD_BACKLIGHT_GPIO = 26, GPIO_MODE_OUTPUT = 1, ESP_OK = 0 };
typedef int esp_err_t;
typedef struct { uint64_t pin_bit_mask; int mode; } gpio_config_t;
static bool high, output, held;
static void (*shutdown_hook)(void);
static int gpio_set_level(int pin, int level) {
    assert(pin == LCD_BACKLIGHT_GPIO);
    high = level;
    return ESP_OK;
}
static int gpio_config(const gpio_config_t *cfg) {
    assert(cfg->pin_bit_mask == (1ULL << LCD_BACKLIGHT_GPIO));
    assert(cfg->mode == GPIO_MODE_OUTPUT && !high);
    output = true;
    return ESP_OK;
}
static int gpio_hold_en(int pin) {
    assert(pin == LCD_BACKLIGHT_GPIO && output && !high);
    held = true;
    return ESP_OK;
}
static int gpio_hold_dis(int pin) {
    assert(pin == LCD_BACKLIGHT_GPIO && output && !high);
    held = false;
    return ESP_OK;
}
static int esp_register_shutdown_handler(void (*hook)(void)) {
    shutdown_hook = hook;
    return ESP_OK;
}

typedef unsigned TickType_t;
static bool swap_uncertain, swap_pending, frame_sync_warning_logged, backlight_on;
static unsigned displayed_framebuffer, pending_framebuffer, ticks, callbacks;
static uint32_t frame_complete_count, pending_completion_count;
static TickType_t xTaskGetTickCount(void) { return ticks; }
#define xSemaphoreTake(sem, timeout) take(timeout)
static void take(TickType_t timeout) {
    if (callbacks) {
        --callbacks;
        ++frame_complete_count;
        ++ticks;
    } else {
        ticks += timeout;
    }
}
"""

CHECKS = r"""
int main(void) {
    high = true;  // stale output latch, even with no hold at cold boot
    assert(backlight_init() == ESP_OK && output && !high && shutdown_hook);
    high = true;
    shutdown_hook();
    assert(held && !high);
    output = false;
    high = true;  // a retained hold must not be released into this state
    assert(backlight_init() == ESP_OK && output && !high && !held);

    swap_pending = true;
    callbacks = 1;  // only the old black frame completes
    assert(!wait_for_pending_swap(10));
    assert(ticks == 10);

    swap_pending = true;
    pending_completion_count = frame_complete_count = UINT32_MAX;
    callbacks = 2;
    assert(wait_for_pending_swap(10) && callbacks == 0);
    backlight_on = true;
    swap_pending = true;
    pending_completion_count = frame_complete_count;
    callbacks = 1;
    assert(wait_for_pending_swap(10) && callbacks == 0);
}
"""


class WaveshareBacklightTests(unittest.TestCase):
    def test_restart_and_first_scanout(self):
        board = BOARD.read_text()
        functions = "\n".join(extract(board, signature) for signature in (
            "static void backlight_shutdown(",
            "static esp_err_t backlight_init(",
            "static bool resolve_pending_swap(",
            "static bool wait_for_pending_swap(",
        ))
        with tempfile.TemporaryDirectory() as tmp:
            program = Path(tmp) / "backlight"
            subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror",
                            "-x", "c", "-", "-o", program], check=True,
                           input=STUBS + functions + CHECKS, text=True)
            subprocess.run([program], check=True)
