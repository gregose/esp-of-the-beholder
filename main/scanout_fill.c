// SPDX-License-Identifier: GPL-3.0-or-later
#include "scanout_fill.h"

#include <string.h>

/* Mirror the forward blit: source index i covers [o + i*d/n, o + (i+1)*d/n),
 * at least one pixel, clamped to the panel; later indices win overlaps. */
static void build_axis(int16_t *table, int panel, int origin, int extent, int source)
{
    for (int p = 0; p < panel; ++p) {
        table[p] = -1;
    }
    for (int i = 0; i < source; ++i) {
        int p0 = origin + (i * extent) / source;
        int p1 = origin + ((i + 1) * extent) / source;
        if (p1 <= p0) {
            p1 = p0 + 1;
        }
        if (p0 < 0) {
            p0 = 0;
        }
        if (p1 > panel) {
            p1 = panel;
        }
        for (int p = p0; p < p1; ++p) {
            table[p] = (int16_t)i;
        }
    }
}

bool scanout_prepare(scanout_frame_t *frame, const scanout_source_t *src, panel_rect_t dst,
                     int panel_w, int panel_h)
{
    if (!frame || !src || panel_w <= 0 || panel_h <= 0 ||
        panel_w > SCANOUT_MAX_PANEL_W || panel_h > SCANOUT_MAX_PANEL_H) {
        return false;
    }
    frame->src = *src;
    frame->dst = dst;
    frame->panel_w = panel_w;
    frame->panel_h = panel_h;
    frame->col_runs = false;
    if (src->format == SCANOUT_BLANK || !src->pixels) {
        frame->src.format = SCANOUT_BLANK;
        return true;
    }
    const int bpp = src->format == SCANOUT_CLUT8 ? 1 : src->format == SCANOUT_RGB565 ? 2 : 0;
    if (!bpp || src->width <= 0 || src->height <= 0 || src->width > 32767 ||
        src->height > 32767 || src->pitch < src->width * bpp ||
        (src->format == SCANOUT_CLUT8 && !src->palette) || dst.w <= 0 || dst.h <= 0) {
        return false;
    }
    if (src->cursor && (src->cursor_w <= 0 || src->cursor_h <= 0 || !src->cursor_palette)) {
        return false;
    }
    build_axis(frame->row_src, panel_h, dst.y, dst.h, src->height);
    build_axis(frame->col_src, panel_w, dst.x, dst.w, src->width);
    frame->col_runs = dst.w >= src->width && src->width <= panel_w &&
                      dst.x >= 0 && dst.x + dst.w <= panel_w;
    if (frame->col_runs) {
        for (int i = 0; i <= src->width; ++i) {
            frame->col_start[i] = (int16_t)(dst.x + (i * dst.w) / src->width);
        }
    }
    return true;
}

/* Cursor rows [*c0, *c1) cover panel row y, using the same forward mapping as
 * the source blit. */
static void cursor_rows(const scanout_frame_t *f, int y, int *c0, int *c1)
{
    const scanout_source_t *s = &f->src;
    *c0 = *c1 = 0;
    for (int cy = 0; cy < s->cursor_h; ++cy) {
        const int sy = s->cursor_y + cy;
        if (sy < 0 || sy >= s->height) {
            continue;
        }
        int y0 = f->dst.y + (sy * f->dst.h) / s->height;
        int y1 = f->dst.y + ((sy + 1) * f->dst.h) / s->height;
        if (y1 <= y0) {
            y1 = y0 + 1;
        }
        if (y >= y0 && y < y1) {
            if (*c0 == *c1) {
                *c0 = cy;
            }
            *c1 = cy + 1;
        }
    }
}

static void apply_cursor(const scanout_frame_t *f, uint16_t *line, int c0, int c1, int left, int right)
{
    const scanout_source_t *s = &f->src;
    for (int cy = c0; cy < c1; ++cy) {
        const uint8_t *row = s->cursor + (size_t)cy * (size_t)s->cursor_w;
        for (int cx = 0; cx < s->cursor_w; ++cx) {
            const int sx = s->cursor_x + cx;
            const uint8_t idx = row[cx];
            if (sx < 0 || sx >= s->width || idx == s->cursor_key) {
                continue;
            }
            const uint16_t col = s->cursor_palette[idx];
            int x0 = f->dst.x + (sx * f->dst.w) / s->width;
            int x1 = f->dst.x + ((sx + 1) * f->dst.w) / s->width;
            if (x1 <= x0) {
                x1 = x0 + 1;
            }
            if (x0 < left) {
                x0 = left;
            }
            for (int px = x0; px < x1 && px < right; ++px) {
                line[px] = col;
            }
        }
    }
}

static void convert_row(const scanout_frame_t *f, uint16_t *line, int sy, int panel_w)
{
    const scanout_source_t *s = &f->src;
    const uint8_t *src = s->pixels + (size_t)sy * (size_t)s->pitch;
    const int16_t *col = f->col_src;
    if (s->format == SCANOUT_CLUT8 && f->col_runs) {
        const uint16_t *pal = s->palette;
        const int16_t *start = f->col_start;
        const int left = start[0], right = start[s->width];
        memset(line, 0, (size_t)left * sizeof(uint16_t));
        for (int sx = 0; sx < s->width; ++sx) {
            const uint16_t c = pal[src[sx]];
            for (int px = start[sx]; px < start[sx + 1]; ++px) {
                line[px] = c;
            }
        }
        memset(line + right, 0, (size_t)(panel_w - right) * sizeof(uint16_t));
    } else if (s->format == SCANOUT_CLUT8) {
        const uint16_t *pal = s->palette;
        for (int px = 0; px < panel_w; ++px) {
            const int sx = col[px];
            line[px] = sx < 0 ? 0 : pal[src[sx]];
        }
    } else if (s->width == panel_w && f->dst.x == 0 && f->dst.w == panel_w) {
        memcpy(line, src, (size_t)panel_w * sizeof(uint16_t));
    } else {
        const uint16_t *src16 = (const uint16_t *)src;
        for (int px = 0; px < panel_w; ++px) {
            const int sx = col[px];
            line[px] = sx < 0 ? 0 : src16[sx];
        }
    }
}

int scanout_fill(const scanout_frame_t *f, uint16_t *out, int pos_px, int count_px, int panel_w)
{
    const int y0 = pos_px / panel_w;
    const int rows = count_px / panel_w;
    const size_t row_bytes = (size_t)panel_w * sizeof(uint16_t);
    const bool blank = !f || f->src.format == SCANOUT_BLANK || !f->src.pixels ||
                       f->panel_w != panel_w;
    const bool cursor = !blank && f->src.cursor;
    int last_sy = -2, last_c0 = 0, last_c1 = 0, converted = 0;
    for (int r = 0; r < rows; ++r) {
        uint16_t *line = out + (size_t)r * (size_t)panel_w;
        const int y = y0 + r;
        const int sy = blank || y >= f->panel_h ? -1 : f->row_src[y];
        int c0 = 0, c1 = 0;
        if (cursor) {
            cursor_rows(f, y, &c0, &c1);
        }
        if (sy == last_sy && c0 == last_c0 && c1 == last_c1 && r > 0) {
            memcpy(line, line - panel_w, row_bytes);
        } else {
            if (sy < 0) {
                memset(line, 0, row_bytes);
            } else {
                convert_row(f, line, sy, panel_w);
                ++converted;
            }
            if (cursor) {
                apply_cursor(f, line, c0, c1, 0, panel_w);
            }
        }
        last_sy = sy;
        last_c0 = c0;
        last_c1 = c1;
    }
    return converted;
}

int scanout_fill_rect(const scanout_frame_t *f, uint16_t *fb, panel_rect_t rect)
{
    int left = rect.x < 0 ? 0 : rect.x;
    int top = rect.y < 0 ? 0 : rect.y;
    int right = rect.x + rect.w, bottom = rect.y + rect.h;
    if (right > f->panel_w) right = f->panel_w;
    if (bottom > f->panel_h) bottom = f->panel_h;
    if (right <= left || bottom <= top) return 0;
    const int pw = f->panel_w;
    if (left == 0 && right == pw) {
        return scanout_fill(f, fb + (size_t)top * pw, top * pw, (bottom - top) * pw, pw);
    }
    const scanout_source_t *s = &f->src;
    const bool blank = s->format == SCANOUT_BLANK || !s->pixels;
    const size_t bytes = (size_t)(right - left) * sizeof(uint16_t);
    int last_sy = -2, last_c0 = 0, last_c1 = 0, converted = 0;
    for (int y = top; y < bottom; ++y) {
        uint16_t *line = fb + (size_t)y * pw;
        int sy = blank ? -1 : f->row_src[y], c0 = 0, c1 = 0;
        if (!blank && s->cursor) cursor_rows(f, y, &c0, &c1);
        if (y > top && sy == last_sy && c0 == last_c0 && c1 == last_c1) {
            memcpy(line + left, line - pw + left, bytes);
        } else {
            const uint8_t *row = sy < 0 ? NULL : s->pixels + (size_t)sy * s->pitch;
            for (int x = left; x < right; ++x) {
                const int sx = sy < 0 ? -1 : f->col_src[x];
                line[x] = sx < 0 ? 0 : s->format == SCANOUT_CLUT8 ?
                    s->palette[row[sx]] : ((const uint16_t *)row)[sx];
            }
            if (sy >= 0) ++converted;
            if (!blank && s->cursor) apply_cursor(f, line, c0, c1, left, right);
        }
        last_sy = sy; last_c0 = c0; last_c1 = c1;
    }
    return converted;
}
