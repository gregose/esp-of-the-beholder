// SPDX-License-Identifier: GPL-3.0-or-later
#include "boot_ui.h"

#include <stdio.h>
#include <string.h>

static const char *const AVAILABLE = "Tap to enter";
static const char *const NOT_FOUND = "Not found on SD card";

uint16_t boot_ui_grey(uint16_t color)
{
    unsigned r = (color >> 11) << 3, g = ((color >> 5) & 63) << 2, b = (color & 31) << 3;
    unsigned luma = (r * 77 + g * 150 + b * 29) >> 8;
    luma = luma * 45 / 100;
    return (uint16_t)((luma >> 3) << 11 | (luma >> 2) << 5 | luma >> 3);
}

int boot_ui_text_width(const char *text)
{
    return (int)strlen(text) * BOOT_FONT_W;
}

static void put(uint16_t *canvas, int x, int y, uint16_t color)
{
    if (x >= 0 && y >= 0 && x < BOOT_UI_W && y < BOOT_UI_H) canvas[y * BOOT_UI_W + x] = color;
}

static void draw_glyphs(uint16_t *canvas, const char *text, int x, int y, uint16_t color)
{
    for (; *text; ++text, x += BOOT_FONT_W) {
        unsigned char c = (unsigned char)*text;
        if (c < BOOT_FONT_FIRST || c > BOOT_FONT_LAST) c = '?';
        const uint8_t *rows = boot_font_glyphs[c - BOOT_FONT_FIRST];
        for (int gy = 0; gy < BOOT_FONT_H; ++gy) {
            for (int gx = 0; gx < BOOT_FONT_W; ++gx) {
                if (rows[gy] & (0x80 >> gx)) put(canvas, x + gx, y + gy, color);
            }
        }
    }
}

void boot_ui_draw_text(uint16_t *canvas, const char *text, int x, int y, uint16_t color,
                       bool shadow)
{
    if (shadow) draw_glyphs(canvas, text, x + 1, y + 1, BOOT_UI_SHADOW);
    draw_glyphs(canvas, text, x, y, color);
}

static void draw_centred(uint16_t *canvas, const char *text, int centre_x, int y, uint16_t color)
{
    boot_ui_draw_text(canvas, text, centre_x - boot_ui_text_width(text) / 2, y, color, true);
}

static void fill(uint16_t *canvas, boot_ui_rect_t r, uint16_t color)
{
    for (int y = r.y; y < r.y + r.h; ++y) {
        for (int x = r.x; x < r.x + r.w; ++x) put(canvas, x, y, color);
    }
}

void boot_ui_draw_image(uint16_t *canvas, const boot_image_t *image, int x, int y, bool grey)
{
    for (int row = 0; row < image->height; ++row) {
        const uint8_t *src = image->pixels + row * image->width;
        for (int col = 0; col < image->width; ++col) {
            uint16_t color = image->palette[src[col]];
            put(canvas, x + col, y + row, grey ? boot_ui_grey(color) : color);
        }
    }
}

static void copy_line(char *out, const char *text)
{
    snprintf(out, BOOT_UI_LINE_MAX + 1, "%s", text);
}

void boot_ui_build_info(char lines[BOOT_UI_INFO_LINES][BOOT_UI_LINE_MAX + 1], const char *board,
                        const char *revision, bool vendor_dirty, const char *app_date,
                        const char *idf_version, const char *scummvm_version)
{
    static const char months[] = "JanFebMarAprMayJunJulAugSepOctNovDec";
    char date[40] = "";
    char month[4] = "";
    int day = 0, year = 0;
    if (app_date && sscanf(app_date, "%3s %d %d", month, &day, &year) == 3) {
        const char *found = strstr(months, month);
        if (found && strlen(month) == 3 && (found - months) % 3 == 0 && day >= 1 && day <= 31 &&
            year >= 2000 && year <= 9999)
            snprintf(date, sizeof(date), "%04d-%02d-%02d", year, (int)(found - months) / 3 + 1, day);
    }
    if (!date[0] && app_date) snprintf(date, sizeof(date), "%s", app_date);
    char text[160];
    copy_line(lines[0], board ? board : "");
    snprintf(text, sizeof(text), "build %.12s%s %s IDF %s", revision ? revision : "?",
             vendor_dirty ? " vendor-dirty" : "", date, idf_version ? idf_version : "?");
    copy_line(lines[1], text);
    snprintf(text, sizeof(text), "Powered by ScummVM %s", scummvm_version ? scummvm_version : "");
    copy_line(lines[2], text);
}

void boot_ui_loading_info(char lines[BOOT_UI_INFO_LINES][BOOT_UI_LINE_MAX + 1], const char *title,
                          const char *scummvm_version)
{
    char text[160];
    copy_line(lines[0], "");
    snprintf(text, sizeof(text), "Loading %s...", title ? title : "");
    copy_line(lines[1], text);
    snprintf(text, sizeof(text), "Powered by ScummVM %s", scummvm_version ? scummvm_version : "");
    copy_line(lines[2], text);
}

void boot_ui_render_splash(uint16_t *canvas, const boot_image_t *splash,
                           const char lines[BOOT_UI_INFO_LINES][BOOT_UI_LINE_MAX + 1])
{
    fill(canvas, (boot_ui_rect_t){0, 0, BOOT_UI_W, BOOT_UI_H}, 0);
    if (splash) boot_ui_draw_image(canvas, splash, 0, 0, false);
    for (int i = 0; i < BOOT_UI_INFO_LINES; ++i) {
        draw_centred(canvas, lines[i], BOOT_UI_W / 2, BOOT_UI_INFO_Y + i * BOOT_UI_INFO_STEP,
                     BOOT_UI_TEXT);
    }
}

boot_ui_rect_t boot_ui_slot_rect(size_t index, size_t count)
{
    static const int two[] = {28, 172};
    int x = count == 1 ? (BOOT_UI_W - BOOT_UI_TILE_W) / 2 : two[index % BOOT_UI_SLOTS];
    return (boot_ui_rect_t){x, BOOT_UI_TILE_Y, BOOT_UI_TILE_W, BOOT_UI_TILE_H};
}

void boot_ui_render_selector(uint16_t *canvas, const boot_image_t *background,
                             const boot_ui_entry_t *entries, size_t count, int selected)
{
    if (count > BOOT_UI_SLOTS) count = BOOT_UI_SLOTS;
    if (background)
        boot_ui_draw_image(canvas, background, 0, 0, false);
    else
        fill(canvas, (boot_ui_rect_t){0, 0, BOOT_UI_W, BOOT_UI_H}, 0);
    for (size_t i = 0; i < count; ++i) {
        const boot_ui_entry_t *e = &entries[i];
        boot_ui_rect_t r = boot_ui_slot_rect(i, count);
        const int f = BOOT_UI_FRAME;
        if ((int)i == selected) {
            fill(canvas, (boot_ui_rect_t){r.x - f, r.y - f, r.w + 2 * f, r.h + 2 * f},
                 BOOT_UI_FRAME_COLOR);
        }
        if (e->tile && e->tile->width == r.w && e->tile->height == r.h) {
            boot_ui_draw_image(canvas, e->tile, r.x, r.y, !e->available);
        } else {
            uint16_t stone = e->available ? BOOT_UI_STONE : boot_ui_grey(BOOT_UI_STONE);
            fill(canvas, r, stone);
            draw_centred(canvas, e->title, r.x + r.w / 2, r.y + r.h / 2 - BOOT_FONT_H / 2,
                         e->available ? BOOT_UI_TEXT : BOOT_UI_DIM);
        }
        draw_centred(canvas, e->available ? AVAILABLE : NOT_FOUND, r.x + r.w / 2,
                     BOOT_UI_CAPTION_Y, e->available ? BOOT_UI_TEXT : BOOT_UI_DIM);
    }
}

int boot_ui_hit_test(int x, int y, size_t count)
{
    if (count > BOOT_UI_SLOTS) count = BOOT_UI_SLOTS;
    for (size_t i = 0; i < count; ++i) {
        boot_ui_rect_t r = boot_ui_slot_rect(i, count);
        const int f = BOOT_UI_FRAME;
        if (x >= r.x - f && x < r.x + r.w + f && y >= r.y - f && y < BOOT_UI_H) return (int)i;
    }
    return -1;
}
