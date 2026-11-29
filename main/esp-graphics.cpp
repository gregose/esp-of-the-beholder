/* ScummVM - Graphic Adventure Engine
 *
 * ScummVM is the legal property of its developers, whose names
 * are too numerous to list here. Please refer to the COPYRIGHT
 * file distributed with this source distribution.
 *
 * This program is free software: you can redistribute it and/or modify
 * it under the terms of the GNU General Public License as published by
 * the Free Software Foundation, either version 3 of the License, or
 * (at your option) any later version.
 *
 * This program is distributed in the hope that it will be useful,
 * but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
 * GNU General Public License for more details.
 *
 * You should have received a copy of the GNU General Public License
 * along with this program.  If not, see <http://www.gnu.org/licenses/>.
 *
 */

#define FORBIDDEN_SYMBOL_ALLOW_ALL

#include "common/config-manager.h"
#include "common/str.h"
#include "common/textconsole.h"
#include "common/translation.h"
#include "engines/engine.h"
#include "graphics/blit.h"
#include "gui/ThemeEngine.h"

#include "esp-graphics.h"
#include "memory_diagnostics.h"
#include "board_display.h"
#include "panel_map.h"

#include "esp_check.h"
#include "esp_err.h"
#include "esp_log.h"
#include "esp_heap_caps.h"
#include "esp_timer.h"

#include <string.h>

#define TAG "EspGraphics"

static inline uint16_t rgb_to_565(int r, int g, int b) {
	return (uint16_t)(((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3));
}

static esp_err_t present(const scanout_source_t *src, const display_rect_t *damage, size_t count) {
	esp_err_t err = board_display_present(src, damage, count);
	if (err != ESP_OK && err != ESP_ERR_TIMEOUT) {
		ESP_LOGE(TAG, "screen presentation failed: %s", esp_err_to_name(err));
	}
	return err;
}

bool EspGraphicsManager::hasFeature(OSystem::Feature f) const {
	if (f == OSystem::kFeatureNoQuit) return true;
	if (f == OSystem::kFeatureCursorPalette) return true;
	if (f == OSystem::kFeatureTouchscreen) return true;
	return false;
}

void EspGraphicsManager::showOverlay(bool inGUI) {
	(void)inGUI;
	if (!_overlayVisible) _sourceDirty = true;
	_overlayVisible = true;
	memory_checkpoint("gui-overlay");
}

void EspGraphicsManager::setFeatureState(OSystem::Feature f, bool enable) {
	if (f == OSystem::kFeatureCursorPalette) {
		_cursorPalEnabled = enable;
		_cursorPalDirty = true;
		_cursorDirty = true;
	}
}

bool EspGraphicsManager::getFeatureState(OSystem::Feature f) const {
	if (f == OSystem::kFeatureCursorPalette) return _cursorPalEnabled;
	return false;
}

void EspGraphicsManager::init() {
	_panelLock = xSemaphoreCreateMutex();
	assert(_panelLock);

	board_display_size(&_panelW, &_panelH);
	_overlay.create(_panelW, _panelH, getOverlayFormat());
	// The boot loading splash stays on the panel until the first game or GUI
	// frame (#71); game frames show board status such as the battery gauge.
	board_display_set_status_mode(BOARD_STATUS_SHOW);

	// Default mapping until initSize() is called.
	_dstX = 0;
	_dstY = 0;
	_dstW = _panelW;
	_dstH = _panelH;
}

void EspGraphicsManager::initSize(uint width, uint height, const Graphics::PixelFormat *format) {
	ESP_LOGI(TAG, "EspGraphicsManager::initSize %u %u", width, height);

	_width = width;
	_height = height;
	_format = format ? *format : Graphics::PixelFormat::createFormatCLUT8();

	_surf.free();
	_surf.create(width, height, _format);

	// The board decides placement; keep it only to map touch points.
	const panel_rect_t dst = board_display_placement(width, height);
	_dstX = dst.x;
	_dstY = dst.y;
	_dstW = dst.w;
	_dstH = dst.h;

	_dirty = Common::Rect(0, 0, width, height);
	_sourceDirty = true;
	_palDirty = true;
}

bool EspGraphicsManager::mapPanelPoint(int panelX, int panelY, int &gameX, int &gameY) const {
	const panel_rect_t dst = {_dstX, _dstY, _dstW, _dstH};
	return panel_map_point(&dst, _panelW, _panelH, _width, _height,
	                       panelX, panelY, &gameX, &gameY);
}

Graphics::Surface *EspGraphicsManager::lockScreen() {
	return &_surf;
}

void EspGraphicsManager::unlockScreen() {
	_dirty = Common::Rect(0, 0, _surf.w, _surf.h);
}

void EspGraphicsManager::copyRectToScreen(const void *buf, int pitch, int x, int y, int w, int h) {
	_surf.copyRectToSurface(buf, pitch, x, y, w, h);
	if (_dirty.isEmpty()) {
		_dirty = Common::Rect(x, y, x + w, y + h);
	} else {
		if (_dirty.top > y) _dirty.top = y;
		if (_dirty.bottom < y + h) _dirty.bottom = y + h;
		if (_dirty.left > x) _dirty.left = x;
		if (_dirty.right < x + w) _dirty.right = x + w;
	}
}

void EspGraphicsManager::setPalette(const byte *colors, uint start, uint num) {
	for (uint i = 0; i < num; i++) {
		if (start + i >= 256) break;
		_pal[(start + i) * 3 + 0] = colors[i * 3 + 0];
		_pal[(start + i) * 3 + 1] = colors[i * 3 + 1];
		_pal[(start + i) * 3 + 2] = colors[i * 3 + 2];
	}
	_palDirty = true;
	_cursorPalDirty = true;
	_cursorDirty = true;
	_dirty = Common::Rect(0, 0, _surf.w, _surf.h);
}

void EspGraphicsManager::grabPalette(byte *colors, uint start, uint num) const {
	for (uint i = 0; i < num * 3; i++) {
		colors[i] = _pal[start * 3 + i];
	}
}

void EspGraphicsManager::copyRectToOverlay(const void *buf, int pitch, int x, int y, int w, int h) {
	_overlay.copyRectToSurface(buf, pitch, x, y, w, h);
	Common::Rect rect(x, y, x + w, y + h);
	if (_overlayDirty.isEmpty()) _overlayDirty = rect;
	else _overlayDirty.extend(rect);
}

void EspGraphicsManager::grabOverlay(Graphics::Surface &surface) const {
	surface.copyFrom(_overlay);
}

int16 EspGraphicsManager::getOverlayHeight() const { return _panelH; }
int16 EspGraphicsManager::getOverlayWidth()  const { return _panelW; }

void EspGraphicsManager::clearOverlay() {
	_overlay.fillRect(Common::Rect(0, 0, _overlay.w, _overlay.h), 0);
	_overlayDirty = Common::Rect(0, 0, _overlay.w, _overlay.h);
}

void EspGraphicsManager::setMouseCursor(const void *buf, uint w, uint h, int hotspotX, int hotspotY,
                                        uint32 keycolor, const Graphics::PixelFormat *format,
                                        const byte *mask, frac_t scaleX, frac_t scaleY) {
	(void)scaleX;
	(void)scaleY;
	_cursorDirty = true;
	free(_cursorData);
	_cursorData = nullptr;
	_cursorW = w;
	_cursorH = h;
	_cursorHotX = hotspotX;
	_cursorHotY = hotspotY;
	_cursorKey = keycolor;
	if (buf && w && h) {
		// We only support CLUT8 cursors here (the common case). Anything
		// else we ignore — ScummVM will still work, the cursor will just
		// be missing.
		if (!format || format->bytesPerPixel == 1) {
			// A fully transparent cursor (e.g. EOB touch mode) stores nothing,
			// so drawing it costs nothing.
			const byte *pixels = (const byte *)buf;
			bool opaque = false;
			for (uint i = 0; i < w * h && !opaque; i++) opaque = pixels[i] != keycolor;
			if (opaque) {
				_cursorData = (byte *)malloc(w * h);
				if (_cursorData) memcpy(_cursorData, buf, w * h);
			}
		}
	}
}

void EspGraphicsManager::setCursorPalette(const byte *colors, uint start, uint num) {
	for (uint i = 0; i < num; i++) {
		if (start + i >= 256) break;
		_cursorPal[(start + i) * 3 + 0] = colors[i * 3 + 0];
		_cursorPal[(start + i) * 3 + 1] = colors[i * 3 + 1];
		_cursorPal[(start + i) * 3 + 2] = colors[i * 3 + 2];
	}
	_cursorPalEnabled = true;
	_cursorPalDirty = true;
	_cursorDirty = true;
}

void EspGraphicsManager::fillCursor(scanout_source_t &src) {
	if (!_cursorVisible || !_cursorData || _cursorW == 0 || _cursorH == 0) return;
	if (_cursorPalDirty) {
		// Use the cursor palette when the engine set and enabled one; otherwise
		// the cursor shares the current game palette.
		const byte *pal = _cursorPalEnabled ? _cursorPal : _pal;
		for (int i = 0; i < 256; i++) {
			_cursorPal16[i] = rgb_to_565(pal[i * 3], pal[i * 3 + 1], pal[i * 3 + 2]);
		}
		_cursorPalDirty = false;
	}
	// Cursor coordinates are in overlay pixels while the overlay is up and in
	// game pixels otherwise: the same space as the presented source.
	src.cursor = _cursorData;
	src.cursor_x = _cursorX - _cursorHotX;
	src.cursor_y = _cursorY - _cursorHotY;
	src.cursor_w = (int)_cursorW;
	src.cursor_h = (int)_cursorH;
	src.cursor_key = _cursorKey;
	src.cursor_palette = _cursorPal16;
}

void EspGraphicsManager::updateScreen() {
	// Rate limit to 30 Hz.
	int64_t now = esp_timer_get_time();
	if (now - _last_time_updated < 1000000 / 30) return;
	_last_time_updated = now;

	xSemaphoreTake(_panelLock, portMAX_DELAY);

	scanout_source_t src = {};
	Common::Rect &dirty = _overlayVisible ? _overlayDirty : _dirty;
	if (dirty.isEmpty() && !_sourceDirty && !_cursorDirty && !board_display_needs_present()) {
		xSemaphoreGive(_panelLock);
		return;
	}
	if (_overlayVisible) {
		// Overlay is authoritative and sized to the panel.
		src.format = SCANOUT_RGB565;
		src.pixels = (const uint8_t *)_overlay.getPixels();
		src.pitch = _overlay.pitch;
		src.width = _overlay.w;
		src.height = _overlay.h;
	} else if (_width == 0 || _height == 0) {
		xSemaphoreGive(_panelLock);
		return;
	} else {
		if (_palDirty && _format.bytesPerPixel == 1) {
			for (int i = 0; i < 256; i++) {
				_pal16[i] = rgb_to_565(_pal[i * 3 + 0], _pal[i * 3 + 1], _pal[i * 3 + 2]);
			}
			_palDirty = false;
		}

		if (_format.bytesPerPixel == 1) {
			src.format = SCANOUT_CLUT8;
			src.palette = _pal16;
		} else if (_format.bytesPerPixel == 2) {
			src.format = SCANOUT_RGB565;
		}
		src.pixels = (const uint8_t *)_surf.getPixels();
		src.pitch = _surf.pitch;
		src.width = (int)_width;
		src.height = (int)_height;
	}
	fillCursor(src);

	Common::Rect cursor;
	if (src.cursor) cursor = Common::Rect(src.cursor_x, src.cursor_y,
	                                     src.cursor_x + src.cursor_w, src.cursor_y + src.cursor_h);
	display_rect_t damage[3];
	size_t count = 0;
	auto addDamage = [&](const Common::Rect &r) {
		if (!r.isEmpty()) damage[count++] = {r.left, r.top, r.width(), r.height()};
	};
	addDamage(_sourceDirty ? Common::Rect(0, 0, src.width, src.height) : dirty);
	if (_cursorDirty && !_sourceDirty) {
		addDamage(_lastCursorRect);
		addDamage(cursor);
	}
	esp_err_t presentErr = present(&src, damage, count);
	if (presentErr == ESP_OK) {
		dirty = Common::Rect();
		_sourceDirty = _cursorDirty = false;
		_lastCursorRect = cursor;
	}

	int64_t dt = esp_timer_get_time() - now;
	if (dt > 33000) {
		ESP_LOGW(TAG, "updateScreen took %d us", (int)dt);
	}
	xSemaphoreGive(_panelLock);
}

void EspGraphicsManager::beginGFXTransaction() {}

OSystem::TransactionError EspGraphicsManager::endGFXTransaction() {
	return OSystem::kTransactionSuccess;
}
