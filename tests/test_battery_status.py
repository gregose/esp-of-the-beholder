# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the production voltage classifier and alternating-buffer icon path."""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HARNESS = r"""
#include <assert.h>
#include <stdlib.h>
#include <string.h>
#include "battery_indicator.h"
#include "panel_rotate.h"

static void seed(battery_status_t *s, int mv) {
    battery_status_init(s, 2000);
    for (int i = 0; i < 4; ++i)
        assert(battery_status_sample(s, true, mv, 0) == BATTERY_UNKNOWN);
    battery_status_sample(s, true, mv, 0);
}

static void levels(void) {
    const int inputs[] = {3300, 3400, 3550, 3680, 3800, 3950};
    for (int i = 0; i < 6; ++i) {
        battery_status_t s;
        seed(&s, inputs[i]);
        assert(s.level == (battery_level_t)(BATTERY_CRITICAL + i));
    }
    battery_status_t s;
    battery_status_init(&s, 2000);
    const int noisy_boot[] = {4200, 3720, 3710, 3730, 2500};
    for (int i = 0; i < 5; ++i) battery_status_sample(&s, true, noisy_boot[i], 0);
    assert(s.filtered_mv == 3720 && s.level == BATTERY_TWO_BARS);
    assert(battery_status_sample(&s, false, 3720, 0) == BATTERY_UNKNOWN);
    for (int i = 0; i < 5; ++i) battery_status_sample(&s, true, 3700, 0);
    assert(s.level == BATTERY_TWO_BARS);
    assert(battery_status_sample(&s, true, 4451, 0) == BATTERY_UNKNOWN);
    assert(battery_status_sample(&s, true, 2499, 0) == BATTERY_UNKNOWN);
    seed(&s, 3900);
    assert(battery_status_sample(&s, true, 3900, 301) == BATTERY_UNKNOWN);
    seed(&s, 3540);
    for (int i = 0; i < 60; ++i) battery_status_sample(&s, true, 3580, 0);
    assert(s.level == BATTERY_LOW);  /* cannot rise without +40 mV */
    s.filtered_mv = 3600;
    for (int i = 0; i < 29; ++i) battery_status_sample(&s, true, 3600, 0);
    assert(s.level == BATTERY_LOW);
    battery_status_sample(&s, true, 3600, 0);
    assert(s.level == BATTERY_ONE_BAR);
    s.filtered_mv = 3300;
    battery_status_sample(&s, true, 3300, 0);
    assert(s.level == BATTERY_CRITICAL);
    /* One high raw window cannot turn a low battery into four bars. */
    seed(&s, 3500);
    battery_status_sample(&s, true, 4200, 0);
    assert(s.level == BATTERY_LOW && s.filtered_mv < 3550);
}

static void buffers(void) {
    enum { W = 1280, H = 720 };
    display_present_t *dp = calloc(1, sizeof(*dp));
    uint16_t *fb[2] = {calloc(W * H, 2), calloc(W * H, 2)};
    uint16_t *reference = calloc(W * H, 2);
    uint16_t *portrait = calloc(W * H, 2);
    uint16_t *src_pixels = malloc(W * H * 2);
    assert(dp && fb[0] && fb[1] && reference && portrait && src_pixels);
    assert(display_present_init(dp, W, H));
    battery_indicator_buffer_t icons[2] = {0};
    for (int i = 0; i < W * H; ++i) src_pixels[i] = 0x2244;
    scanout_source_t src = {.format = SCANOUT_RGB565, .pixels = (const uint8_t *)src_pixels,
                           .width = 320, .height = 200, .pitch = 640};
    const panel_rect_t fit = panel_fit_rect(W, H, 320, 200);
    const panel_rect_t icon = battery_indicator_placement(W, H, fit);
    assert(icon.x == 1224 && icon.w == 48 && icon.x >= fit.x + fit.w);
    assert(!battery_indicator_placement(W, H, (panel_rect_t){0,0,W,H}).w);
    for (int frame = 0; frame < 24; ++frame) {
        const unsigned target = frame % 2;
        const battery_level_t level = (battery_level_t)((frame / 2) % 7);
        if (frame == 14) display_present_invalidate(dp); /* uncertain swap */
        const display_rect_t dirty = {10, 10, 2, 2};
        src_pixels[10 * 320 + 10] = (uint16_t)(frame + 1);
        assert(display_present_compose(dp, target, fb[target], &src, fit, &dirty, 1));
        panel_rect_t drawn = battery_indicator_compose(&icons[target], fb[target], W, H,
                                                       fit, level, true, dp->written, dp->written_count);
        assert(drawn.w == 48);
        /* A fresh reference frame followed by the same small decoration. */
        scanout_frame_t f;
        assert(scanout_prepare(&f, &src, fit, W, H));
        scanout_fill(&f, reference, 0, W * H, W);
        battery_indicator_buffer_t fresh = {0};
        battery_indicator_compose(&fresh, reference, W, H, fit, level, true, NULL, 0);
        assert(!memcmp(fb[target], reference, W * H * 2));
        assert(!battery_indicator_compose(&icons[target], fb[target], W, H,
                                          fit, level, true, NULL, 0).w);
        /* The production rotation must carry the decoration into the panel. */
        panel_rotate_copy(PANEL_ROTATE_90, W, H, fb[target], portrait,
                          (panel_rect_t){0,0,W,H});
        panel_rect_t p = panel_rotate_rect(PANEL_ROTATE_90, W, H, icon);
        unsigned lit = 0;
        for (int y = p.y; y < p.y + p.h; ++y)
            for (int x = p.x; x < p.x + p.w; ++x) lit += portrait[y * H + x] != 0;
        assert(lit > 0);
    }
    /* Full-screen GUI overlay is authoritative: no icon and no stale pixels. */
    src.width = W; src.height = H; src.pitch = W * 2;
    for (unsigned target = 0; target < 2; ++target) {
        panel_rect_t full = {0,0,W,H};
        assert(display_present_compose(dp, target, fb[target], &src, full, NULL, 0));
        assert(!battery_indicator_compose(&icons[target], fb[target], W, H, full,
                                         BATTERY_LOW, true, dp->written, dp->written_count).w);
        assert(!memcmp(fb[target], src_pixels, W * H * 2));
    }
    /* Returning to gameplay recreates both icons, even without game damage. */
    src.width = 320; src.height = 200; src.pitch = 640;
    for (unsigned target = 0; target < 2; ++target) {
        assert(display_present_compose(dp, target, fb[target], &src, fit, NULL, 0));
        assert(battery_indicator_compose(&icons[target], fb[target], W, H, fit,
                                        BATTERY_UNKNOWN, true, dp->written, dp->written_count).w);
    }
    free(dp); free(fb[0]); free(fb[1]); free(reference); free(portrait); free(src_pixels);
}

/* Every interior mark keeps clear background inside the 3-pixel outline. */
static void clearance(void) {
    enum { W = 128, H = 64 };
    static uint16_t px[W * H];
    const panel_rect_t source = {0, 0, 40, H};
    const panel_rect_t r = battery_indicator_placement(W, H, source);
    assert(r.w == 48);
    for (int level = BATTERY_UNKNOWN; level <= BATTERY_FOUR_BARS; ++level) {
        memset(px, 0, sizeof(px));
        battery_indicator_buffer_t record = {0};
        battery_indicator_compose(&record, px, W, H, source, (battery_level_t)level, true, NULL, 0);
        unsigned marks = 0;
        for (int y = 3; y < 18; ++y) {
            for (int x = 3; x < 39; ++x) {
                const uint16_t c = px[(r.y + y) * W + r.x + x];
                if (y < 5 || y > 15 || x < 5 || x > 36) assert(c == 0);
                marks += c != 0;
            }
        }
        assert(marks > 0);
    }
}

/* Boot screens hide the gauge (#71): an icon left in either buffer is cleared
 * back to the border when that buffer is next presented, and never over the
 * source. */
static void hidden(void) {
    enum { W = 1280, H = 720 };
    static uint16_t fb[2][W * H], reference[W * H];
    const panel_rect_t fit = panel_fit_rect(W, H, 320, 200);
    battery_indicator_buffer_t icons[2] = {0};
    for (unsigned target = 0; target < 2; ++target)
        assert(battery_indicator_compose(&icons[target], fb[target], W, H, fit,
                                         BATTERY_TWO_BARS, true, NULL, 0).w == 48);
    for (unsigned target = 0; target < 2; ++target) {
        assert(battery_indicator_compose(&icons[target], fb[target], W, H, fit,
                                         BATTERY_TWO_BARS, false, NULL, 0).w == 48);
        assert(!memcmp(fb[target], reference, sizeof(reference)));
        assert(!battery_indicator_compose(&icons[target], fb[target], W, H, fit,
                                          BATTERY_TWO_BARS, false, NULL, 0).w);
    }
    /* Showing again redraws it. */
    assert(battery_indicator_compose(&icons[0], fb[0], W, H, fit, BATTERY_TWO_BARS, true,
                                     NULL, 0).w == 48);
    /* A source now covering the old icon is left alone. */
    for (int i = 0; i < W * H; ++i) fb[0][i] = 0x1234;
    const panel_rect_t full = {0, 0, W, H};
    assert(!battery_indicator_compose(&icons[0], fb[0], W, H, full, BATTERY_TWO_BARS, false,
                                      NULL, 0).w);
    for (int i = 0; i < W * H; ++i) assert(fb[0][i] == 0x1234);
}

int main(void) { levels(); buffers(); clearance(); hidden(); return 0; }
"""


class BatteryStatusTests(unittest.TestCase):
    def test_voltage_levels_and_composed_buffers(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "battery.c"
            binary = Path(directory) / "battery"
            source.write_text(HARNESS)
            result = subprocess.run(
                [shutil.which("cc") or "cc", "-std=c11", "-O1", "-Wall", "-Wextra",
                 "-Werror", "-I", str(ROOT / "main"), str(source),
                 *[str(ROOT / "main" / name) for name in
                   ("battery_status.c", "battery_indicator.c", "display_present.c",
                    "scanout_fill.c", "panel_map.c", "panel_rotate.c")],
                 "-o", str(binary)],
                capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            subprocess.run([str(binary)], check=True, timeout=30)


if __name__ == "__main__":
    unittest.main()
