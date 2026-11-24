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
#include "board_sunton.h"
#include "panel_map.h"

#include "esp_check.h"
#include "esp_err.h"
#include "esp_log.h"
#include "esp_heap_caps.h"
#include "esp_timer.h"

#include <string.h>

#define TAG "EspGraphics"

#define PANEL_W  800
#define PANEL_H  480

static inline uint16_t rgb_to_565(int r, int g, int b) {
	return (uint16_t)(((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3));
}

static esp_err_t presentPanelBuffer(const uint16_t *pixels) {
	esp_err_t err = sunton_screen_present(pixels);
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
	_overlayVisible = true;
	memory_checkpoint("gui-overlay");
}

void EspGraphicsManager::setFeatureState(OSystem::Feature f, bool enable) {
	if (f == OSystem::kFeatureCursorPalette) _cursorPalEnabled = enable;
}

bool EspGraphicsManager::getFeatureState(OSystem::Feature f) const {
	if (f == OSystem::kFeatureCursorPalette) return _cursorPalEnabled;
	return false;
}

void EspGraphicsManager::init() {
	_panelLock = xSemaphoreCreateMutex();
	assert(_panelLock);

	_overlay.create(_panelW, _panelH, getOverlayFormat());
	if (sunton_screen_begin_render(&_panelfb) == ESP_OK) {
		memset(_panelfb, 0, (size_t)_panelW * _panelH * sizeof(uint16_t));
		presentPanelBuffer(_panelfb);
		_panelfb = nullptr;
	}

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

	// Preserve aspect ratio; center on the panel.
	const panel_rect_t dst = panel_fit_rect(_panelW, _panelH, width, height);
	_dstX = dst.x;
	_dstY = dst.y;
	_dstW = dst.w;
	_dstH = dst.h;

	// Blank one safe back buffer; the other is released by the frame-complete callback.
	if (sunton_screen_begin_render(&_panelfb) == ESP_OK) {
		memset(_panelfb, 0, (size_t)_panelW * _panelH * sizeof(uint16_t));
		presentPanelBuffer(_panelfb);
		_panelfb = nullptr;
	}

	_dirty = Common::Rect(0, 0, width, height);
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
	_dirty = Common::Rect(0, 0, _surf.w, _surf.h);
}

void EspGraphicsManager::grabPalette(byte *colors, uint start, uint num) const {
	for (uint i = 0; i < num * 3; i++) {
		colors[i] = _pal[start * 3 + i];
	}
}

void EspGraphicsManager::copyRectToOverlay(const void *buf, int pitch, int x, int y, int w, int h) {
	_overlay.copyRectToSurface(buf, pitch, x, y, w, h);
}

void EspGraphicsManager::grabOverlay(Graphics::Surface &surface) const {
	surface.copyFrom(_overlay);
}

int16 EspGraphicsManager::getOverlayHeight() const { return _panelH; }
int16 EspGraphicsManager::getOverlayWidth()  const { return _panelW; }

void EspGraphicsManager::clearOverlay() {
	_overlay.fillRect(Common::Rect(0, 0, _overlay.w, _overlay.h), 0);
}

void EspGraphicsManager::setMouseCursor(const void *buf, uint w, uint h, int hotspotX, int hotspotY,
                                        uint32 keycolor, const Graphics::PixelFormat *format,
                                        const byte *mask, frac_t scaleX, frac_t scaleY) {
	(void)scaleX;
	(void)scaleY;
	if (_cursorData && _width && _height) {
		// Repaint once so the previous shape is erased.
		_dirty = Common::Rect(0, 0, _width, _height);
	}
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
}

void EspGraphicsManager::drawCursorInto(uint16_t *fb, int fb_w, int fb_h,
                                        int originX, int originY, int scaleW, int scaleH) {
	if (!_cursorVisible || !_cursorData || _cursorW == 0 || _cursorH == 0) return;

	// Use the cursor palette when the engine set and enabled one; otherwise
	// the cursor shares the current game palette.
	const byte *pal = _cursorPalEnabled ? _cursorPal : _pal;

	// Choose the source coordinate space we're scaling from. When the
	// overlay is up the cursor coords are in panel/overlay pixels (1:1
	// with the destination, so no scaling). When a game is running,
	// they're in game pixels and we scale into the dst rect.
	int srcW, srcH;
	if (_overlayVisible) {
		srcW = _panelW;
		srcH = _panelH;
	} else {
		srcW = (int)_width;
		srcH = (int)_height;
	}
	if (srcW <= 0 || srcH <= 0) return;

	int gx = _cursorX - _cursorHotX;
	int gy = _cursorY - _cursorHotY;
	for (uint cy = 0; cy < _cursorH; cy++) {
		int srcY = gy + cy;
		if (srcY < 0 || srcY >= srcH) continue;
		int panelYStart = originY + (srcY * scaleH) / srcH;
		int panelYEnd   = originY + ((srcY + 1) * scaleH) / srcH;
		if (panelYEnd <= panelYStart) panelYEnd = panelYStart + 1;
		for (uint cx = 0; cx < _cursorW; cx++) {
			int srcX = gx + cx;
			if (srcX < 0 || srcX >= srcW) continue;
			byte idx = _cursorData[cy * _cursorW + cx];
			if (idx == _cursorKey) continue;
			const uint16_t col = rgb_to_565(pal[idx * 3], pal[idx * 3 + 1], pal[idx * 3 + 2]);
			int panelXStart = originX + (srcX * scaleW) / srcW;
			int panelXEnd   = originX + ((srcX + 1) * scaleW) / srcW;
			if (panelXEnd <= panelXStart) panelXEnd = panelXStart + 1;
			for (int py = panelYStart; py < panelYEnd && py < fb_h; py++) {
				if (py < 0) continue;
				uint16_t *row = &fb[py * fb_w];
				for (int px = panelXStart; px < panelXEnd && px < fb_w; px++) {
					if (px < 0) continue;
					row[px] = col;
				}
			}
		}
	}
}

esp_err_t EspGraphicsManager::flushToPanel(const Common::Rect &r) {
	if (r.isEmpty()) {
		sunton_screen_cancel_render();
		_panelfb = nullptr;
		return ESP_OK;
	}
	esp_err_t err = presentPanelBuffer(_panelfb);
	_panelfb = nullptr;
	return err;
}

void EspGraphicsManager::updateScreen() {
	// Rate limit to 30 Hz.
	int64_t now = esp_timer_get_time();
	if (now - _last_time_updated < 1000000 / 30) return;
	_last_time_updated = now;

	xSemaphoreTake(_panelLock, portMAX_DELAY);

	if (_overlayVisible) {
		if (sunton_screen_begin_render(&_panelfb) != ESP_OK) {
			xSemaphoreGive(_panelLock);
			return;
		}
		// Overlay is authoritative: copy the whole overlay surface into the
		// panel FB 1:1 (overlay is sized to the panel).
		memcpy(_panelfb, _overlay.getPixels(), (size_t)_panelW * _panelH * sizeof(uint16_t));
		drawCursorInto(_panelfb, _panelW, _panelH, 0, 0, _panelW, _panelH);
		presentPanelBuffer(_panelfb);
		_panelfb = nullptr;
		xSemaphoreGive(_panelLock);
		return;
	}

	if (_width == 0 || _height == 0) {
		xSemaphoreGive(_panelLock);
		return;
	}

	if (_palDirty && _format.bytesPerPixel == 1) {
		for (int i = 0; i < 256; i++) {
			_pal16[i] = rgb_to_565(_pal[i * 3 + 0], _pal[i * 3 + 1], _pal[i * 3 + 2]);
		}
		_palDirty = false;
	}

	if (_dirty.isEmpty() && (!_cursorVisible || !_cursorData)) {
		xSemaphoreGive(_panelLock);
		return;
	}

	// Framebuffers alternate, so the back buffer may contain an older frame.
	// Rebuild the complete game image before each swap.
	Common::Rect dirty(0, 0, _width, _height);

	// Clamp dirty to game bounds.
	if (dirty.left < 0) dirty.left = 0;
	if (dirty.top < 0) dirty.top = 0;
	if (dirty.right > (int)_width) dirty.right = _width;
	if (dirty.bottom > (int)_height) dirty.bottom = _height;

	if (sunton_screen_begin_render(&_panelfb) != ESP_OK) {
		_dirty = Common::Rect(0, 0, _width, _height);
		xSemaphoreGive(_panelLock);
		return;
	}

	// Clear letterbox bands, which may contain an overlay or an older mapping.
	const size_t rowBytes = (size_t)_panelW * sizeof(uint16_t);
	if (_dstY > 0) {
		memset(_panelfb, 0, (size_t)_dstY * rowBytes);
	}
	if (_dstY + _dstH < _panelH) {
		memset(&_panelfb[(_dstY + _dstH) * _panelW], 0,
		       (size_t)(_panelH - _dstY - _dstH) * rowBytes);
	}
	if (_dstX > 0 || _dstX + _dstW < _panelW) {
		for (int y = _dstY; y < _dstY + _dstH; ++y) {
			if (_dstX > 0) {
				memset(&_panelfb[y * _panelW], 0, (size_t)_dstX * sizeof(uint16_t));
			}
			if (_dstX + _dstW < _panelW) {
				memset(&_panelfb[y * _panelW + _dstX + _dstW], 0,
				       (size_t)(_panelW - _dstX - _dstW) * sizeof(uint16_t));
			}
		}
	}

	// Nearest-neighbour blit the dirty region into the panel framebuffer.
	if (_format.bytesPerPixel == 1) {
		const uint8_t *srcBase = (const uint8_t *)_surf.getPixels();
		int srcPitch = _surf.pitch;
		for (int sy = dirty.top; sy < dirty.bottom; sy++) {
			int py0 = _dstY + (sy * _dstH) / (int)_height;
			int py1 = _dstY + ((sy + 1) * _dstH) / (int)_height;
			if (py1 <= py0) py1 = py0 + 1;
			if (py0 < 0) py0 = 0;
			if (py1 > _panelH) py1 = _panelH;
			const uint8_t *srcRow = srcBase + sy * srcPitch;
			for (int sx = dirty.left; sx < dirty.right; sx++) {
				uint16_t col = _pal16[srcRow[sx]];
				int px0 = _dstX + (sx * _dstW) / (int)_width;
				int px1 = _dstX + ((sx + 1) * _dstW) / (int)_width;
				if (px1 <= px0) px1 = px0 + 1;
				if (px0 < 0) px0 = 0;
				if (px1 > _panelW) px1 = _panelW;
				for (int py = py0; py < py1; py++) {
					uint16_t *dst = &_panelfb[py * _panelW + px0];
					for (int px = px0; px < px1; px++) *dst++ = col;
				}
			}
		}
	} else if (_format.bytesPerPixel == 2) {
		const uint16_t *srcBase = (const uint16_t *)_surf.getPixels();
		int srcPitchPx = _surf.pitch / 2;
		for (int sy = dirty.top; sy < dirty.bottom; sy++) {
			int py0 = _dstY + (sy * _dstH) / (int)_height;
			int py1 = _dstY + ((sy + 1) * _dstH) / (int)_height;
			if (py1 <= py0) py1 = py0 + 1;
			if (py0 < 0) py0 = 0;
			if (py1 > _panelH) py1 = _panelH;
			const uint16_t *srcRow = srcBase + sy * srcPitchPx;
			for (int sx = dirty.left; sx < dirty.right; sx++) {
				uint16_t col = srcRow[sx];
				int px0 = _dstX + (sx * _dstW) / (int)_width;
				int px1 = _dstX + ((sx + 1) * _dstW) / (int)_width;
				if (px1 <= px0) px1 = px0 + 1;
				if (px0 < 0) px0 = 0;
				if (px1 > _panelW) px1 = _panelW;
				for (int py = py0; py < py1; py++) {
					uint16_t *dst = &_panelfb[py * _panelW + px0];
					for (int px = px0; px < px1; px++) *dst++ = col;
				}
			}
		}
	}

	// Software cursor overlay on top of the dirty region.
	drawCursorInto(_panelfb, _panelW, _panelH, _dstX, _dstY, _dstW, _dstH);

	esp_err_t presentErr = flushToPanel(dirty);
	_dirty = presentErr == ESP_OK ? Common::Rect() : Common::Rect(0, 0, _width, _height);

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
