# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the pure-C landscape-to-panel rotation used by portrait-native boards.

The harness compiles production ``main/panel_rotate.c`` with the present path
(``display_present.c``, ``scanout_fill.c``, ``panel_map.c``). It checks point,
inverse and rectangle mapping for every rotation, partial copies against a
per-pixel reference, and that rotating only ``display_present``'s written
rectangles keeps two double-buffered portrait panels identical to a full
rotation of their landscape shadows across a damage sequence.
"""

import shutil
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

HARNESS = textwrap.dedent(r"""
    #include <stdio.h>
    #include <stdlib.h>
    #include <string.h>
    #include "display_present.h"
    #include "panel_rotate.h"

    static unsigned seed = 7;
    static unsigned rnd(void) { seed = seed * 1103515245u + 12345u; return seed >> 8; }

    static void reference(panel_rotation_t rot, int lw, int lh, const uint16_t *src,
                          uint16_t *dst, panel_rect_t r)
    {
        for (int y = r.y; y < r.y + r.h; ++y)
            for (int x = r.x; x < r.x + r.w; ++x) {
                int px, py, pw, ph;
                panel_rotate_size(rot, lw, lh, &pw, &ph);
                panel_rotate_point(rot, lw, lh, x, y, &px, &py);
                dst[py * pw + px] = src[y * lw + x];
            }
    }

    static int check_geometry(panel_rotation_t rot, int lw, int lh)
    {
        int pw, ph;
        panel_rotate_size(rot, lw, lh, &pw, &ph);
        size_t n = (size_t)lw * lh;
        uint16_t *src = malloc(n * 2), *got = malloc(n * 2), *want = malloc(n * 2);
        for (size_t i = 0; i < n; ++i) src[i] = (uint16_t)rnd();
        for (int y = 0; y < lh; ++y)
            for (int x = 0; x < lw; ++x) {
                int px, py, ux, uy;
                if (!panel_rotate_point(rot, lw, lh, x, y, &px, &py) ||
                    px < 0 || py < 0 || px >= pw || py >= ph ||
                    !panel_unrotate_point(rot, lw, lh, px, py, &ux, &uy) || ux != x || uy != y) {
                    printf("point rot=%d %dx%d (%d,%d) failed\n", rot, lw, lh, x, y);
                    return 1;
                }
            }
        int ux, uy;
        if (panel_unrotate_point(rot, lw, lh, pw, 0, &ux, &uy) ||
            panel_unrotate_point(rot, lw, lh, 0, -1, &ux, &uy) ||
            panel_rotate_point(rot, lw, lh, lw, 0, &ux, &uy)) {
            printf("range rot=%d failed\n", rot); return 1;
        }
        for (int t = 0; t < 200; ++t) {
            panel_rect_t r = {(int)(rnd() % (lw + 8)) - 4, (int)(rnd() % (lh + 8)) - 4,
                              (int)(rnd() % (lw / 2 + 2)), (int)(rnd() % (lh / 2 + 2))};
            for (size_t i = 0; i < n; ++i) got[i] = want[i] = (uint16_t)(0xA5A5 ^ i);
            panel_rect_t c = r;
            if (c.x < 0) { c.w += c.x; c.x = 0; }
            if (c.y < 0) { c.h += c.y; c.y = 0; }
            if (c.x + c.w > lw) c.w = lw - c.x;
            if (c.y + c.h > lh) c.h = lh - c.y;
            if (c.w > 0 && c.h > 0) reference(rot, lw, lh, src, want, c);
            panel_rotate_copy(rot, lw, lh, src, got, r);
            if (memcmp(got, want, n * 2)) {
                printf("copy rot=%d rect=%d,%d %dx%d mismatch\n", rot, r.x, r.y, r.w, r.h);
                return 1;
            }
            panel_rect_t pr = panel_rotate_rect(rot, lw, lh, r);
            if (c.w > 0 && c.h > 0) {
                int minx = pw, miny = ph, maxx = -1, maxy = -1;
                int xs[2] = {c.x, c.x + c.w - 1}, ys[2] = {c.y, c.y + c.h - 1};
                for (int a = 0; a < 2; ++a)
                    for (int b = 0; b < 2; ++b) {
                        int px, py;
                        panel_rotate_point(rot, lw, lh, xs[a], ys[b], &px, &py);
                        if (px < minx) minx = px;
                        if (py < miny) miny = py;
                        if (px > maxx) maxx = px;
                        if (py > maxy) maxy = py;
                    }
                if (pr.x != minx || pr.y != miny || pr.w != maxx - minx + 1 ||
                    pr.h != maxy - miny + 1) {
                    printf("rect rot=%d mismatch\n", rot); return 1;
                }
            } else if (pr.w || pr.h) {
                printf("empty rect rot=%d not empty\n", rot); return 1;
            }
        }
        free(src); free(got); free(want);
        return 0;
    }

    /* Two landscape shadows and two portrait panels, as a double-buffered
     * portrait-native board would keep them. */
    static int check_sequence(panel_rotation_t rot)
    {
        enum { LW = 1280, LH = 720, GW = 320, GH = 200 };
        static display_present_t dp;
        if (!display_present_init(&dp, LW, LH)) return 1;
        int pw, ph;
        panel_rotate_size(rot, LW, LH, &pw, &ph);
        size_t n = (size_t)LW * LH;
        uint16_t *shadow[2], *panel[2], *before = malloc(n * 2), *want = malloc(n * 2);
        for (int b = 0; b < 2; ++b) {
            shadow[b] = malloc(n * 2); panel[b] = malloc(n * 2);
            for (size_t i = 0; i < n; ++i) shadow[b][i] = panel[b][i] = (uint16_t)rnd();
        }
        uint8_t *game = malloc(GW * GH);
        for (int i = 0; i < GW * GH; ++i) game[i] = (uint8_t)rnd();
        uint16_t palette[256], cursor_palette[256];
        uint8_t cursor[16 * 16];
        for (int i = 0; i < 256; ++i) palette[i] = cursor_palette[i] = (uint16_t)rnd();
        for (int i = 0; i < 256; ++i) cursor[i] = (uint8_t)rnd();
        panel_rect_t dst = panel_fit_rect(LW, LH, GW, GH);
        if (dst.x != 64 || dst.y != 0 || dst.w != 1152 || dst.h != 720) {
            printf("EOB landscape placement %d,%d %dx%d\n", dst.x, dst.y, dst.w, dst.h);
            return 1;
        }
        for (int frame = 0; frame < 40; ++frame) {
            display_rect_t damage[3];
            size_t count = frame % 7 == 3 ? 0 : 1 + rnd() % 3;
            for (size_t d = 0; d < count; ++d) {
                display_rect_t r = {(int)(rnd() % GW), (int)(rnd() % GH),
                                    1 + (int)(rnd() % 40), 1 + (int)(rnd() % 30)};
                for (int y = r.y; y < r.y + r.h && y < GH; ++y)
                    for (int x = r.x; x < r.x + r.w && x < GW; ++x) game[y * GW + x] ^= 0x33;
                damage[d] = r;
            }
            if (frame == 11) palette[5] ^= 0xFFFF;
            scanout_source_t src = {
                .format = SCANOUT_CLUT8, .pixels = game, .pitch = GW, .width = GW, .height = GH,
                .palette = palette, .cursor = frame % 5 ? cursor : NULL,
                .cursor_x = frame * 3 % GW, .cursor_y = frame * 5 % GH,
                .cursor_w = 16, .cursor_h = 16, .cursor_key = 0, .cursor_palette = cursor_palette,
            };
            unsigned b = frame & 1;
            memcpy(before, shadow[b], n * 2);
            if (!display_present_compose(&dp, b, shadow[b], &src, dst, damage, count)) {
                printf("compose failed frame %d\n", frame); return 1;
            }
            uint64_t written = 0;
            for (size_t i = 0; i < dp.written_count; ++i) {
                panel_rect_t r = dp.written[i];
                written += (uint64_t)r.w * r.h;
                panel_rotate_copy(rot, LW, LH, shadow[b], panel[b], r);
            }
            display_present_stats_t st = display_present_take_stats(&dp);
            if (written != st.pixels_written) {
                printf("written area %llu != stats %llu\n", (unsigned long long)written,
                       (unsigned long long)st.pixels_written);
                return 1;
            }
            for (int y = 0; y < LH; ++y)
                for (int x = 0; x < LW; ++x) {
                    if (before[y * LW + x] == shadow[b][y * LW + x]) continue;
                    int inside = 0;
                    for (size_t i = 0; i < dp.written_count && !inside; ++i) {
                        panel_rect_t r = dp.written[i];
                        inside = x >= r.x && x < r.x + r.w && y >= r.y && y < r.y + r.h;
                    }
                    if (!inside) { printf("unreported write at %d,%d\n", x, y); return 1; }
                }
            reference(rot, LW, LH, shadow[b], want, (panel_rect_t){0, 0, LW, LH});
            if (memcmp(want, panel[b], n * 2)) {
                printf("panel %u diverged from rotated shadow at frame %d\n", b, frame);
                return 1;
            }
        }
        for (int b = 0; b < 2; ++b) { free(shadow[b]); free(panel[b]); }
        free(before); free(want); free(game);
        return 0;
    }

    int main(void)
    {
        int bad = 0;
        for (int rot = 0; rot < 4; ++rot) {
            bad |= check_geometry((panel_rotation_t)rot, 37, 23);
            bad |= check_geometry((panel_rotation_t)rot, 64, 33);
        }
        bad |= check_sequence(PANEL_ROTATE_90);
        bad |= check_sequence(PANEL_ROTATE_270);
        if (!bad) puts("PASS");
        return bad;
    }
""")


class PanelRotateTests(unittest.TestCase):
    def test_rotation_and_written_rect_sequence(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / "harness.c"
            binary = Path(temp) / "harness"
            source.write_text(HARNESS)
            subprocess.run([shutil.which("cc") or "cc", "-std=c11", "-O1", "-Wall", "-Wextra",
                            "-Werror", f"-I{ROOT / 'main'}", str(source),
                            *(str(ROOT / "main" / name) for name in (
                                "panel_rotate.c", "display_present.c", "scanout_fill.c",
                                "panel_map.c")),
                            "-o", str(binary)], check=True)
            result = subprocess.run([str(binary)], capture_output=True, text=True, timeout=300)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("PASS", result.stdout)


if __name__ == "__main__":
    unittest.main()
