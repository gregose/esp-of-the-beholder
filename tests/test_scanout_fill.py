# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare the board-agnostic present path with the framebuffer blit it replaced.

The C harness compiles the production ``main/scanout_fill.c``,
``main/display_present.c`` and ``main/panel_map.c`` and checks every composed
panel buffer pixel-for-pixel against a copy of the pre-contract
``EspGraphicsManager::updateScreen``/``drawCursorInto`` code: letterbox
clearing, forward nearest-neighbour blit, full overlay copy and the CLUT8
software cursor with its key color and palette selection. Both sides start
from different stale buffer contents, as an alternating back buffer would.
Host results do not measure on-device timing or PSRAM contention.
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

    static unsigned seed = 1;
    static unsigned rnd(void) { seed = seed * 1103515245u + 12345u; return seed >> 8; }
    static uint16_t rgb_to_565(int r, int g, int b)
    {
        return (uint16_t)(((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3));
    }

    /* Backend state, named as in EspGraphicsManager. */
    typedef struct {
        int panelW, panelH;
        int overlayVisible;
        int width, height, bpp, pitch;   /* game surface */
        uint8_t *surf;
        uint8_t pal[256 * 3], cursorPal[256 * 3];
        int cursorPalEnabled;
        uint16_t *overlay;               /* panelW x panelH RGB565 */
        int cursorVisible, cursorX, cursorY, cursorHotX, cursorHotY;
        unsigned cursorW, cursorH;
        uint32_t cursorKey;
        uint8_t *cursorData;
    } state_t;

    /* Copy of the pre-contract drawCursorInto. */
    static void legacy_cursor(const state_t *s, uint16_t *fb, int fb_w, int fb_h,
                              int originX, int originY, int scaleW, int scaleH)
    {
        if (!s->cursorVisible || !s->cursorData || s->cursorW == 0 || s->cursorH == 0) return;
        const uint8_t *pal = s->cursorPalEnabled ? s->cursorPal : s->pal;
        int srcW = s->overlayVisible ? s->panelW : s->width;
        int srcH = s->overlayVisible ? s->panelH : s->height;
        if (srcW <= 0 || srcH <= 0) return;
        int gx = s->cursorX - s->cursorHotX, gy = s->cursorY - s->cursorHotY;
        for (unsigned cy = 0; cy < s->cursorH; cy++) {
            int srcY = gy + cy;
            if (srcY < 0 || srcY >= srcH) continue;
            int py0 = originY + (srcY * scaleH) / srcH;
            int py1 = originY + ((srcY + 1) * scaleH) / srcH;
            if (py1 <= py0) py1 = py0 + 1;
            for (unsigned cx = 0; cx < s->cursorW; cx++) {
                int srcX = gx + cx;
                if (srcX < 0 || srcX >= srcW) continue;
                uint8_t idx = s->cursorData[cy * s->cursorW + cx];
                if (idx == s->cursorKey) continue;
                uint16_t col = rgb_to_565(pal[idx * 3], pal[idx * 3 + 1], pal[idx * 3 + 2]);
                int px0 = originX + (srcX * scaleW) / srcW;
                int px1 = originX + ((srcX + 1) * scaleW) / srcW;
                if (px1 <= px0) px1 = px0 + 1;
                for (int py = py0; py < py1 && py < fb_h; py++) {
                    if (py < 0) continue;
                    for (int px = px0; px < px1 && px < fb_w; px++) {
                        if (px < 0) continue;
                        fb[py * fb_w + px] = col;
                    }
                }
            }
        }
    }

    /* Copy of the pre-contract updateScreen drawing (overlay and game). */
    static void legacy_frame_at(const state_t *s, uint16_t *fb, panel_rect_t d)
    {
        const int W = s->panelW, H = s->panelH;
        if (s->overlayVisible) {
            memcpy(fb, s->overlay, (size_t)W * H * 2);
            legacy_cursor(s, fb, W, H, 0, 0, W, H);
            return;
        }
        memset(fb, 0, (size_t)W * H * 2);
        uint16_t pal16[256];
        for (int i = 0; i < 256; i++)
            pal16[i] = rgb_to_565(s->pal[i * 3], s->pal[i * 3 + 1], s->pal[i * 3 + 2]);
        for (int sy = 0; sy < s->height; sy++) {
            int py0 = d.y + (sy * d.h) / s->height, py1 = d.y + ((sy + 1) * d.h) / s->height;
            if (py1 <= py0) py1 = py0 + 1;
            if (py0 < 0) py0 = 0;
            if (py1 > H) py1 = H;
            const uint8_t *row = s->surf + sy * s->pitch;
            for (int sx = 0; sx < s->width; sx++) {
                uint16_t col = s->bpp == 1 ? pal16[row[sx]] : ((const uint16_t *)row)[sx];
                int px0 = d.x + (sx * d.w) / s->width, px1 = d.x + ((sx + 1) * d.w) / s->width;
                if (px1 <= px0) px1 = px0 + 1;
                if (px0 < 0) px0 = 0;
                if (px1 > W) px1 = W;
                for (int py = py0; py < py1; py++)
                    for (int px = px0; px < px1; px++) fb[py * W + px] = col;
            }
        }
        legacy_cursor(s, fb, W, H, d.x, d.y, d.w, d.h);
    }

    static void legacy_frame(const state_t *s, uint16_t *fb)
    {
        legacy_frame_at(s, fb, panel_fit_rect(s->panelW, s->panelH, s->width, s->height));
    }

    /* What EspGraphicsManager::updateScreen now reports to the board. */
    static void contract_source(const state_t *s, scanout_source_t *src, uint16_t *pal16,
                                uint16_t *cursorPal16)
    {
        memset(src, 0, sizeof(*src));
        for (int i = 0; i < 256; i++)
            pal16[i] = rgb_to_565(s->pal[i * 3], s->pal[i * 3 + 1], s->pal[i * 3 + 2]);
        if (s->overlayVisible) {
            src->format = SCANOUT_RGB565;
            src->pixels = (const uint8_t *)s->overlay;
            src->pitch = s->panelW * 2; src->width = s->panelW; src->height = s->panelH;
        } else {
            src->format = s->bpp == 1 ? SCANOUT_CLUT8 : SCANOUT_RGB565;
            src->palette = pal16;
            src->pixels = s->surf; src->pitch = s->pitch;
            src->width = s->width; src->height = s->height;
        }
        if (s->cursorVisible && s->cursorData && s->cursorW && s->cursorH) {
            const uint8_t *pal = s->cursorPalEnabled ? s->cursorPal : s->pal;
            for (int i = 0; i < 256; i++)
                cursorPal16[i] = rgb_to_565(pal[i * 3], pal[i * 3 + 1], pal[i * 3 + 2]);
            src->cursor = s->cursorData;
            src->cursor_x = s->cursorX - s->cursorHotX;
            src->cursor_y = s->cursorY - s->cursorHotY;
            src->cursor_w = (int)s->cursorW; src->cursor_h = (int)s->cursorH;
            src->cursor_key = s->cursorKey;
            src->cursor_palette = cursorPal16;
        }
    }

    static int compare(const char *name, const state_t *s, display_present_t *dp)
    {
        const int W = s->panelW, H = s->panelH;
        uint16_t *want = malloc((size_t)W * H * 2), *got = malloc((size_t)W * H * 2);
        for (int i = 0; i < W * H; i++) { want[i] = (uint16_t)rnd(); got[i] = (uint16_t)rnd(); }
        legacy_frame(s, want);
        static uint16_t pal16[256], cursorPal16[256];
        scanout_source_t src;
        contract_source(s, &src, pal16, cursorPal16);
        panel_rect_t dst = panel_fit_rect(W, H, src.width, src.height);
        display_rect_t damage = {0, 0, src.width, src.height};
        int bad = 0;
        if (!display_present_compose(dp, rnd() & 1, got, &src, dst, &damage, 1)) {
            printf("%s: compose rejected\n", name);
            bad = 1;
        } else if (memcmp(want, got, (size_t)W * H * 2)) {
            for (int i = 0; i < W * H; i++) if (want[i] != got[i]) {
                printf("%s: first mismatch x=%d y=%d want=%04x got=%04x\n", name,
                       i % W, i / W, want[i], got[i]);
                break;
            }
            bad = 1;
        }
        free(want); free(got);
        return bad;
    }

    static void fill(uint8_t *p, size_t n) { for (size_t i = 0; i < n; i++) p[i] = (uint8_t)rnd(); }

    static void make_state(state_t *s, int pw, int ph, int overlay, int w, int h, int bpp, int pad,
                           int cw, int ch, int cx, int cy, int hx, int hy, uint32_t key,
                           int cursorPalEnabled)
    {
        memset(s, 0, sizeof(*s));
        s->panelW = pw; s->panelH = ph; s->overlayVisible = overlay;
        s->width = w; s->height = h; s->bpp = bpp; s->pitch = w * bpp + pad;
        s->surf = malloc((size_t)s->pitch * h); fill(s->surf, (size_t)s->pitch * h);
        s->overlay = malloc((size_t)pw * ph * 2); fill((uint8_t *)s->overlay, (size_t)pw * ph * 2);
        fill(s->pal, sizeof(s->pal)); fill(s->cursorPal, sizeof(s->cursorPal));
        s->cursorPalEnabled = cursorPalEnabled;
        s->cursorVisible = cw > 0;
        s->cursorW = (unsigned)cw; s->cursorH = (unsigned)ch;
        s->cursorX = cx; s->cursorY = cy; s->cursorHotX = hx; s->cursorHotY = hy;
        s->cursorKey = key;
        if (cw > 0) {
            s->cursorData = malloc((size_t)cw * ch);
            for (int i = 0; i < cw * ch; i++)
                s->cursorData[i] = (rnd() & 3) ? (uint8_t)rnd() : (uint8_t)key;
        }
    }

    static void free_state(state_t *s) { free(s->surf); free(s->overlay); free(s->cursorData); }

    static int step(const char *label, const state_t *s, display_present_t *dp,
                    uint16_t **buffers, unsigned buffer, panel_rect_t dst,
                    const display_rect_t *damage, size_t count, int work)
    {
        static uint16_t pal[256], cp[256];
        scanout_source_t src;
        contract_source(s, &src, pal, cp);
        uint16_t *want = malloc((size_t)s->panelW * s->panelH * 2);
        legacy_frame_at(s, want, dst);
        int bad = !display_present_compose(dp, buffer, buffers[buffer], &src, dst, damage, count);
        if (bad || memcmp(want, buffers[buffer], (size_t)s->panelW * s->panelH * 2)) {
            printf("%s: sequence mismatch buffer=%u\n", label, buffer);
            bad = 1;
        }
        display_present_stats_t st = display_present_take_stats(dp);
        const uint64_t full = (uint64_t)s->panelW * s->panelH;
        if ((work == 0 && (st.pixels_written || st.rows_written || st.rows_converted)) ||
            (work == 1 && (!st.pixels_written || st.pixels_written >= full)) ||
            (work == 2 && (st.pixels_written != full || st.full_redraws != 1))) {
            printf("%s: unexpected work px=%llu full=%llu\n", label,
                   (unsigned long long)st.pixels_written, (unsigned long long)full);
            bad = 1;
        }
        if (!strcmp(label, "eob-unchanged") || !strcmp(label, "eob-partial") ||
            !strcmp(label, "eob-full") || !strcmp(label, "eob-cursor")) {
            printf("work %s: px=%llu rows=%llu conv_rows=%llu baseline_px=%llu baseline_rows=%d\n",
                   label, (unsigned long long)st.pixels_written,
                   (unsigned long long)st.rows_written, (unsigned long long)st.rows_converted,
                   (unsigned long long)full, s->panelH);
            if (!strcmp(label, "eob-partial") &&
                (st.pixels_written != 288 || st.rows_written != 12 || st.rows_converted != 5)) {
                printf("EOB partial work threshold failed\n"); bad = 1;
            }
        }
        free(want);
        return bad;
    }

    static void change_game(state_t *s, display_rect_t r)
    {
        for (int y = r.y; y < r.y + r.h && y < s->height; ++y)
            for (int x = r.x; x < r.x + r.w && x < s->width; ++x)
                if (x >= 0 && y >= 0)
                    for (int b = 0; b < s->bpp; ++b) s->surf[y * s->pitch + x * s->bpp + b] ^= 0x5a;
    }

    static int sequence(int pw, int ph, int w, int h, int bpp, int clipped)
    {
        state_t s;
        make_state(&s, pw, ph, 0, w, h, bpp, 4, 16, 16, 100, 50, 0, 0, 0, 1);
        static display_present_t dp;
        display_present_init(&dp, pw, ph);
        uint16_t *buffers[2];
        for (int b = 0; b < 2; ++b) {
            buffers[b] = malloc((size_t)pw * ph * 2);
            fill((uint8_t *)buffers[b], (size_t)pw * ph * 2);
        }
        panel_rect_t dst = panel_fit_rect(pw, ph, w, h);
        if (clipped) dst = (panel_rect_t){-17, -13, pw + 35, ph + 27};
        const int eob = pw == 800 && ph == 480 && w == 320 && bpp == 1 && !clipped;
        int bad = 0;
        #define STEP(label, b, d, n, work) bad |= step(label, &s, &dp, buffers, b, dst, d, n, work)
        STEP("warm-0", 0, NULL, 0, 2);
        STEP("warm-1", 1, NULL, 0, 2);
        STEP(eob ? "eob-unchanged" : "unchanged", 0, NULL, 0, 0);
        STEP("unchanged-other", 1, NULL, 0, 0);
        display_rect_t r = {40, 50, 10, 5};
        change_game(&s, r);
        STEP(eob ? "eob-partial" : "partial", 0, &r, 1, 1);
        display_rect_t r2 = {200, 130, 7, 3};
        change_game(&s, r2);
        STEP("same-buffer-second-edit", 0, &r2, 1, 1);
        STEP("inactive-catches-both-edits", 1, NULL, 0, 1);
        STEP("caught-up", 0, NULL, 0, 0);

        s.cursorX = 200; s.cursorY = 120;
        STEP(eob ? "eob-cursor" : "cursor-move", 0, NULL, 0, 1);
        s.cursorX = -8; s.cursorY = h - 4;
        STEP("cursor-clip", 0, NULL, 0, 1);
        STEP("cursor-history", 1, NULL, 0, 1);
        s.cursorVisible = 0;
        STEP("cursor-hide", 1, NULL, 0, -1);
        STEP("cursor-hide-other", 0, NULL, 0, -1);
        s.cursorVisible = 1;
        STEP("cursor-show", 0, NULL, 0, -1);
        s.cursorX = 75; s.cursorY = 35;
        STEP("cursor-return", 1, NULL, 0, -1);
        fill(s.cursorData, (size_t)s.cursorW * s.cursorH);
        display_rect_t cr = {s.cursorX, s.cursorY, (int)s.cursorW, (int)s.cursorH};
        STEP("in-place-shape", 0, &cr, 1, 1);
        STEP("shape-other", 1, NULL, 0, 1);
        uint8_t *new_cursor = malloc(9 * 7);
        fill(new_cursor, 9 * 7);
        free(s.cursorData); s.cursorData = new_cursor;
        s.cursorW = 9; s.cursorH = 7; s.cursorHotX = 3; s.cursorHotY = 2;
        STEP("replacement-shape-hotspot", 0, NULL, 0, 1);
        STEP("replacement-shape-other", 1, NULL, 0, 1);
        display_rect_t under_cursor = {s.cursorX - 3, s.cursorY - 2, 9, 7};
        change_game(&s, under_cursor);
        STEP("source-under-cursor", 0, &under_cursor, 1, 1);
        STEP("source-under-cursor-other", 1, NULL, 0, 1);
        s.cursorKey = 0x1ff;
        STEP("cursor-key", 0, NULL, 0, 1);
        s.cursorPal[3] ^= 0xf8;
        STEP("same-pointer-cursor-palette", 1, NULL, 0, 1);
        s.cursorPalEnabled = 0;
        STEP("cursor-palette-selection", 0, NULL, 0, 1);
        s.pal[6] ^= 0xf8;
        STEP("same-pointer-game-palette", 1, NULL, 0, bpp == 1 ? -1 : 1);
        STEP("palette-other", 0, NULL, 0, -1);
        display_rect_t full = {0, 0, w, h};
        change_game(&s, full);
        STEP(eob ? "eob-full" : "full-source", 0, &full, 1, -1);
        STEP("full-source-other", 1, NULL, 0, -1);
        /* Overflow the bounded set while the other buffer is inactive. */
        for (int i = 0; i < 12; ++i) {
            display_rect_t small = {i * 20, 10, 2, 2};
            change_game(&s, small);
            STEP("bounded-history", 0, &small, 1, -1);
        }
        STEP("bounded-history-other", 1, NULL, 0, -1);
        display_rect_t edge = {-3, -2, 8, 7};
        change_game(&s, edge);
        STEP("negative-damage", 1, &edge, 1, -1);
        display_rect_t empty[] = {{w + 5, h + 5, 10, 10}, {0, 0, -1, -1}};
        STEP("off-source-damage", 1, empty, 2, 0);

        s.overlayVisible = 1;
        dst = (panel_rect_t){0, 0, pw, ph};
        STEP("overlay-switch", 0, NULL, 0, 2);
        STEP("overlay-switch-other", 1, NULL, 0, 2);
        display_rect_t gui = {15, 20, 9, 6};
        for (int y = gui.y; y < gui.y + gui.h; ++y)
            for (int x = gui.x; x < gui.x + gui.w; ++x) s.overlay[y * pw + x] ^= 0xffff;
        STEP("overlay-partial", 0, &gui, 1, 1);
        STEP("overlay-partial-other", 1, NULL, 0, 1);
        STEP("overlay-unchanged", 0, NULL, 0, 0);
        memset(s.overlay, 0, (size_t)pw * ph * 2);
        display_rect_t overlay_full = {0, 0, pw, ph};
        STEP("overlay-clear", 1, &overlay_full, 1, 2);
        s.overlayVisible = 0;
        dst = panel_fit_rect(pw, ph, w, h);
        STEP("return-to-game", 0, NULL, 0, 2);
        STEP("return-to-game-other", 1, NULL, 0, 2);
        dst.x += 5; dst.w -= 10;
        STEP("geometry-change", 0, NULL, 0, 2);
        STEP("geometry-change-other", 1, NULL, 0, 2);
        display_present_invalidate(&dp);
        memset(buffers[0], 0xaa, (size_t)pw * ph * 2);
        STEP("uncertain-swap-recovery", 0, NULL, 0, 2);
        STEP("uncertain-swap-other", 1, NULL, 0, 2);
        STEP("recovered-unchanged", 0, NULL, 0, 0);
        uint16_t *replacement = malloc((size_t)pw * ph * 2);
        free(buffers[0]); buffers[0] = replacement;
        STEP("replacement-buffer", 0, NULL, 0, 2);
        /* Reinitialization changes both dimensions and pitch. */
        state_t resized;
        make_state(&resized, pw, ph, 0, 251, 173, bpp, 6, 9, 7, 5, 5, 0, 0, 0, 0);
        free_state(&s); s = resized;
        dst = panel_fit_rect(pw, ph, s.width, s.height);
        STEP("source-reinit", 0, NULL, 0, 2);
        STEP("source-reinit-other", 1, NULL, 0, 2);
        STEP("source-reinit-unchanged", 0, NULL, 0, 0);
        #undef STEP
        free(buffers[0]); free(buffers[1]); free_state(&s);
        return bad;
    }

    int main(void)
    {
        static display_present_t dp;
        int bad = 0;
        bad |= sequence(800, 480, 320, 200, 1, 0);
        bad |= sequence(800, 480, 333, 211, 1, 0);
        bad |= sequence(800, 480, 1024, 768, 1, 0);
        bad |= sequence(800, 480, 320, 200, 2, 0);
        bad |= sequence(1024, 600, 320, 200, 1, 0);
        bad |= sequence(720, 1280, 333, 211, 1, 0);
        bad |= sequence(800, 480, 1024, 768, 1, 1);
        struct { const char *name; int pw, ph, overlay, w, h, bpp, pad, cw, ch, cx, cy, hx, hy;
                 uint32_t key; int cpe; } cases[] = {
            {"eob-clut8", 800, 480, 0, 320, 200, 1, 0, 16, 16, 100, 50, 0, 0, 0, 0},
            {"eob-no-cursor", 800, 480, 0, 320, 200, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0},
            {"eob-cursor-edges", 800, 480, 0, 320, 200, 1, 8, 32, 32, 310, -8, 2, 3, 255, 1},
            {"eob-cursor-topleft", 800, 480, 0, 320, 200, 1, 0, 11, 7, -5, 196, 0, 0, 7, 1},
            {"eob-large-cursor", 800, 480, 0, 320, 200, 1, 0, 48, 40, 300, 180, 4, 4, 3, 0},
            {"eob-key-out-of-range", 800, 480, 0, 320, 200, 1, 0, 9, 9, 20, 20, 0, 0, 0x1ff, 0},
            {"clut8-640x400", 800, 480, 0, 640, 400, 1, 0, 8, 8, 0, 0, 0, 0, 0, 0},
            {"clut8-downscale", 800, 480, 0, 1024, 768, 1, 0, 9, 9, 1000, 700, 0, 0, 0, 1},
            {"clut8-oddscale", 800, 480, 0, 333, 211, 1, 3, 5, 5, 200, 100, 0, 0, 0, 0},
            {"rgb565-scaled", 800, 480, 0, 320, 200, 2, 4, 12, 20, 2, 2, 0, 0, 0, 1},
            {"rgb565-panel", 800, 480, 0, 800, 480, 2, 0, 12, 20, 790, 470, 0, 0, 0, 1},
            {"overlay", 800, 480, 1, 320, 200, 1, 0, 32, 32, 790, 470, 0, 0, 0, 1},
            {"overlay-game-palette", 800, 480, 1, 320, 200, 1, 0, 20, 20, 400, 240, 10, 10, 0, 0},
            {"overlay-no-cursor", 800, 480, 1, 320, 200, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0},
            /* Other panels: nothing in the contract is Sunton-specific. */
            {"p4-1024x600-eob", 1024, 600, 0, 320, 200, 1, 0, 16, 16, 160, 100, 0, 0, 0, 0},
            {"portrait-720x1280-eob", 720, 1280, 0, 320, 200, 1, 0, 16, 16, 160, 100, 0, 0, 0, 0},
            {"p4-1024x600-overlay", 1024, 600, 1, 320, 200, 1, 0, 16, 16, 1000, 590, 0, 0, 0, 1},
        };
        for (unsigned i = 0; i < sizeof(cases) / sizeof(cases[0]); i++) {
            state_t s;
            make_state(&s, cases[i].pw, cases[i].ph, cases[i].overlay, cases[i].w, cases[i].h,
                       cases[i].bpp, cases[i].pad, cases[i].cw, cases[i].ch, cases[i].cx,
                       cases[i].cy, cases[i].hx, cases[i].hy, cases[i].key, cases[i].cpe);
            if (!display_present_init(&dp, s.panelW, s.panelH)) { printf("init failed\n"); return 1; }
            bad |= compare(cases[i].name, &s, &dp);
            display_present_stats_t st = display_present_take_stats(&dp);
            if (st.frames != 1 || st.pixels_written != (uint64_t)s.panelW * s.panelH ||
                st.rows_written != (uint64_t)s.panelH || st.rows_converted > st.rows_written) {
                printf("%s: bad counters\n", cases[i].name);
                bad = 1;
            }
            printf("%s: px=%llu rows=%llu conv_rows=%llu damage_px=%llu\n", cases[i].name,
                   (unsigned long long)st.pixels_written, (unsigned long long)st.rows_written,
                   (unsigned long long)st.rows_converted, (unsigned long long)st.damage_pixels);
            free_state(&s);
        }

        /* A blank source (init/initSize) clears the whole panel. */
        display_present_init(&dp, 800, 480);
        static uint16_t fb[800 * 480];
        memset(fb, 0xff, sizeof(fb));
        scanout_source_t blank = {0};
        if (!display_present_compose(&dp, 0, fb, &blank, panel_fit_rect(800, 480, 0, 0), NULL, 0)) {
            printf("blank rejected\n"); bad = 1;
        }
        for (int i = 0; i < 800 * 480; i++) if (fb[i]) { printf("blank not black\n"); bad = 1; break; }

        /* Invalid sources are rejected and leave the buffer untouched. */
        uint8_t px[320 * 200] = {0};
        uint16_t pal[256] = {0};
        scanout_source_t bogus = {SCANOUT_CLUT8, px, 319, 320, 200, pal, NULL, 0, 0, 0, 0, 0, NULL};
        memset(fb, 0x5a, sizeof(fb));
        if (display_present_compose(&dp, 0, fb, &bogus, (panel_rect_t){16, 0, 768, 480}, NULL, 0)) {
            printf("short pitch accepted\n"); bad = 1;
        }
        bogus.pitch = 320; bogus.palette = NULL;
        if (display_present_compose(&dp, 0, fb, &bogus, (panel_rect_t){16, 0, 768, 480}, NULL, 0)) {
            printf("missing palette accepted\n"); bad = 1;
        }
        bogus.palette = pal; bogus.cursor = px; bogus.cursor_w = 4; bogus.cursor_h = 4;
        if (display_present_compose(&dp, 0, fb, &bogus, (panel_rect_t){16, 0, 768, 480}, NULL, 0)) {
            printf("cursor without palette accepted\n"); bad = 1;
        }
        for (size_t i = 0; i < 800 * 480; i++) if (fb[i] != 0x5a5a) { printf("rejected compose wrote\n"); bad = 1; break; }
        if (display_present_init(&dp, SCANOUT_MAX_PANEL_W + 1, 480)) { printf("oversize panel accepted\n"); bad = 1; }

        puts(bad ? "FAIL" : "PASS");
        return bad;
    }
""")


def build_harness(temp, harness):
    source = Path(temp) / "harness.c"
    binary = Path(temp) / "harness"
    source.write_text(harness)
    subprocess.run([shutil.which("cc") or "cc", "-std=c11", "-O1", "-Wall", "-Wextra",
                    "-Werror", f"-I{ROOT / 'main'}", str(source),
                    str(ROOT / "main/scanout_fill.c"), str(ROOT / "main/display_present.c"),
                    str(ROOT / "main/panel_map.c"), "-o", str(binary)], check=True)
    return binary


class PresentContractTests(unittest.TestCase):
    def test_compose_matches_legacy_framebuffer_path(self):
        with tempfile.TemporaryDirectory() as temp:
            binary = build_harness(temp, HARNESS)
            result = subprocess.run([str(binary)], capture_output=True, text=True, timeout=120)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("PASS", result.stdout)
            print("\n".join(line for line in result.stdout.splitlines() if line.startswith("work ")))


if __name__ == "__main__":
    unittest.main()
