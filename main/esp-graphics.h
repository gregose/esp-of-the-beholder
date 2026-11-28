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

#ifndef BACKENDS_GRAPHICS_ESP_H
#define BACKENDS_GRAPHICS_ESP_H

#include "backends/graphics/graphics.h"
#include "graphics/surface.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "scanout_fill.h"

class EspGraphicsManager : public GraphicsManager {
public:
	virtual ~EspGraphicsManager() {}

	void init();
	bool hasFeature(OSystem::Feature f) const override;
	void setFeatureState(OSystem::Feature f, bool enable) override;
	bool getFeatureState(OSystem::Feature f) const override;

#ifdef USE_RGB_COLOR
	Graphics::PixelFormat getScreenFormat() const override {
		return _format;
	}

	Common::List<Graphics::PixelFormat> getSupportedFormats() const override {
		Common::List<Graphics::PixelFormat> list;
		list.push_back(Graphics::PixelFormat(2, 5, 6, 5, 0, 11,  5,  0,  0));
		list.push_back(Graphics::PixelFormat::createFormatCLUT8());
		return list;
	}
#endif
	void initSize(uint width, uint height, const Graphics::PixelFormat *format = NULL) override;

	int getScreenChangeID() const override { return 0; }

	void beginGFXTransaction() override;
	OSystem::TransactionError endGFXTransaction() override;

	int16 getHeight() const override { return _height; }
	int16 getWidth() const override { return _width; }
	void setPalette(const byte *colors, uint start, uint num) override;
	void grabPalette(byte *colors, uint start, uint num) const override;
	void copyRectToScreen(const void *buf, int pitch, int x, int y, int w, int h) override;
	Graphics::Surface *lockScreen() override;
	void unlockScreen() override;
	void fillScreen(uint32 col) override {}
	void fillScreen(const Common::Rect &r, uint32 col) override {}
	void updateScreen() override;
	void setShakePos(int shakeXOffset, int shakeYOffset) override {}
	void setFocusRectangle(const Common::Rect& rect) override {}
	void clearFocusRectangle() override {}

	void showOverlay(bool inGUI) override;
	void hideOverlay() override {
		if (_overlayVisible) _sourceDirty = true;
		_overlayVisible = false;
	}
	bool isOverlayVisible() const override { return _overlayVisible; }
	// RGB565 as used in display
	Graphics::PixelFormat getOverlayFormat() const override { return Graphics::PixelFormat(2, 5, 6, 5, 0, 11, 5, 0, 0); }
	void clearOverlay() override;
	void grabOverlay(Graphics::Surface &surface) const override;
	void copyRectToOverlay(const void *buf, int pitch, int x, int y, int w, int h) override;
	int16 getOverlayHeight() const override;
	int16 getOverlayWidth() const override;

	bool showMouse(bool visible) override {
		bool prev = _cursorVisible;
		if (prev != visible) _cursorDirty = true;
		_cursorVisible = visible;
		return prev;
	}
	void warpMouse(int x, int y) override {
		if (_cursorX != x || _cursorY != y) _cursorDirty = true;
		_cursorX = x;
		_cursorY = y;
	}
	void setMouseCursor(const void *buf, uint w, uint h, int hotspotX, int hotspotY,
	                    uint32 keycolor, const Graphics::PixelFormat *format,
	                    const byte *mask, frac_t scaleX, frac_t scaleY) override;
	void setCursorPalette(const byte *colors, uint start, uint num) override;
	bool mapPanelPoint(int panelX, int panelY, int &gameX, int &gameY) const;

private:
	void fillCursor(scanout_source_t &src);

	uint _width = 0;
	uint _height = 0;
	Graphics::PixelFormat _format;
	Graphics::Surface _surf;              // game framebuffer (CLUT8 or RGB565)
	byte _pal[256 * 3];
	uint16_t _pal16[256];
	bool _palDirty = true;
	Common::Rect _dirty;
	Common::Rect _overlayDirty;
	Common::Rect _lastCursorRect;
	bool _sourceDirty = true;
	bool _cursorDirty = true;
	bool _overlayVisible = false;
	int64_t _last_time_updated = 0;

	// Panel size reported by the board layer (overlay resolution).
	int _panelW = 0;
	int _panelH = 0;

	// Board-chosen game placement, kept only for touch mapping.
	int _dstX = 0;          // destination origin on panel
	int _dstY = 0;
	int _dstW = 0;          // destination area size on panel
	int _dstH = 0;

	// Overlay surface (always panel resolution, RGB565).
	Graphics::Surface _overlay;

	// Software mouse cursor.
	bool _cursorVisible = false;
	int _cursorX = 0;
	int _cursorY = 0;
	int _cursorHotX = 0;
	int _cursorHotY = 0;
	uint _cursorW = 0;
	uint _cursorH = 0;
	uint32 _cursorKey = 0;
	byte *_cursorData = nullptr;
	byte _cursorPal[256 * 3];
	uint16_t _cursorPal16[256];
	bool _cursorPalEnabled = false;
	bool _cursorPalDirty = true;

	SemaphoreHandle_t _panelLock = nullptr;
};

#endif
