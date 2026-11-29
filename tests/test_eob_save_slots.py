# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the vendored EOB save/load slot dialog loop on the host with scripted input.

The test extracts GUI_EoB::selectSaveSlotDialog, getHighlightSlot and the
touch page-button helpers verbatim from gui_eob.cpp and compiles them against a
minimal engine stub. Each frame supplies checkInput()'s result, the pointer
position and whether the left button is down, so the real dialog code decides
how the touch page buttons scroll its 990 slots.
"""

import ctypes
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_eob_memorize_menu import extract  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
KYRA = ROOT / "third_party/scummvm/engines/kyra"
GUI_EOB = KYRA / "gui/gui_eob.cpp"

# DOS game key values from KyraEngine_v1::setupKeyMap.
KEYS = {"SPACE": 61, "RETURN": 43, "ESCAPE": 110, "UP": 96, "KP8": 96,
        "DOWN": 98, "KP2": 98, "PAGEUP": 101, "KP7": 91, "PAGEDOWN": 103, "KP1": 93}

STUB = r"""
#include <cstdarg>
#include <cstdio>
#include <cstring>
#include <map>
#include <string>

typedef unsigned char uint8;
typedef signed char int8;
typedef short int16;
typedef unsigned int uint32;

namespace Common {
struct Point { int16 x, y; Point(int px = 0, int py = 0) : x(px), y(py) {} };
enum Platform { kPlatformDOS, kPlatformSegaCD, kPlatformFMTowns };
enum Language { EN_ANY, ZH_TWN };
enum RenderMode { kRenderDefault, kRenderCGA };
enum KeyCode { %(keycodes)s };
struct EventManager {
	enum { LBUTTON = 1 };
	int buttons = 0;
	int getButtonState() const { return buttons; }
};
struct String {
	std::string s;
	String() {}
	String(const char *str) : s(str) {}
	static String format(const char *fmt, ...) {
		char buf[128];
		va_list va;
		va_start(va, fmt);
		vsnprintf(buf, sizeof(buf), fmt, va);
		va_end(va);
		String r;
		r.s = buf;
		return r;
	}
	const char *c_str() const { return s.c_str(); }
};
}

#include "eob_touch.h"

namespace Kyra {
enum { kDebugLevelTouch = 1 };
static std::string touchLog;
inline void debugC(int, const char *fmt, ...) {
	char buf[160];
	va_list va;
	va_start(va, fmt);
	vsnprintf(buf, sizeof(buf), fmt, va);
	va_end(va);
	touchLog += buf;
	touchLog += "\n";
}

struct OSystem { uint32 ms = 0; uint32 getMillis() { return ms; } void delayMillis(uint32 d) { ms += d; } };
struct SegaRenderer { template<class... A> void render(A...) {} };
struct Screen {
	enum FontId { FID_6_FNT, FID_8_FNT };
	SegaRenderer renderer;
	FontId cur = FID_8_FNT;
	int fills = 0;
	FontId setFont(FontId f) { FontId o = cur; cur = f; return o; }
	int getTextWidth(const char *s) { return cur == FID_6_FNT ? 6 * (int)strlen(s) : 8 * (int)strlen(s); }
	template<class... A> void fillRect(A...) { ++fills; }
	template<class... A> void printText(A...) {}
	template<class... A> void set16bitShadingLevel(A...) {}
	template<class... A> void sega_clearTextBuffer(A...) {}
	template<class... A> void sega_loadTextBufferToVRAM(A...) {}
	void updateScreen() {}
	SegaRenderer *sega_getRenderer() { return &renderer; }
};
struct TextDisplayer { template<class... A> void printShadedText(A...) {} };
struct GuiSettings { struct { uint8 frame1, frame2, guiColorWhite, guiColorBlack; int fill; } colors; };
struct Flags { Common::Platform platform; Common::Language lang; };

struct EoBCoreEngine {
	std::map<int, int16> _keyMap;
	bool _configTouchControls = false;
	int _configTouchRepeatDelayMs = 350, _configTouchRepeatStepMs = 250;
	Common::RenderMode _configRenderMode = Common::kRenderDefault;
	Flags _flags = { Common::kPlatformDOS, Common::EN_ANY };
	GuiSettings _gui = {};
	OSystem sys;
	OSystem *_system = &sys;
	Common::EventManager events;
	Common::EventManager *_eventMan = &events;
	TextDisplayer txt;
	TextDisplayer *_txt = &txt;
	const int *script = nullptr;
	int frames = 0, frame = 0, extraFrames = 0;
	int *offsetPtr = nullptr;
	int *offsets = nullptr;
	Common::Point mouse = Common::Point(0, 0);

	const Flags &gameFlags() const { return _flags; }
	const GuiSettings *guiSettings() const { return &_gui; }
	bool shouldQuit() const { return extraFrames > 0; }
	void delayUntil(uint32 t) { if ((int)(t - sys.ms) > 0) sys.ms = t; }
	void removeInputTop() {}
	bool posWithinRect(int x, int y, int x1, int y1, int x2, int y2) const {
		return !(x < x1 || x > x2 || y < y1 || y > y2);
	}
	Common::Point getMousePos() const { return mouse; }
	// One scripted (input, x, y, button) frame per dialog iteration; the
	// offset each frame starts with is recorded for the test.
	int checkInput(void *, bool, int) {
		if (frame >= frames) {
			++extraFrames;
			return 0;
		}
		offsets[frame] = *offsetPtr;
		const int *f = script + frame++ * 4;
		mouse = Common::Point(f[1], f[2]);
		events.buttons = f[3];
		return f[0];
	}
};

class GUI_EoB {
public:
	EoBCoreEngine *_vm;
	Screen screen;
	Screen *_screen = &screen;
	int16 _saveSlotX = 0, _saveSlotY = 0;
	int16 slotIds[6] = {};
	int16 *_saveSlotIdTemp = slotIds;
	int _savegameOffset = 0;
	int _loadAutosaveRows = 0;
	const int _numSlotsVisible;

	explicit GUI_EoB(EoBCoreEngine *vm) : _vm(vm), _numSlotsVisible(vm->_flags.platform == Common::kPlatformSegaCD ? 5 : 6) {}
	int selectSaveSlotDialog(int x, int y, int id);
	int getHighlightSlot();
	EoBTouch::SaveSlotLayout saveSlotTouchLayout();
	void drawSaveSlotPageButton(const EoBTouch::SaveSlotLayout &layout, int dir, bool pressed);
	void drawSaveSlotDialog(int, int, int) {}
	void setupSaveMenuSlots() {}
	void drawSaveSlotButton(int, int, bool) {}
	void drawMenuButtonBox(int, int, int, int, bool, bool) {}
};

%(dialog)s

%(highlight)s

%(layout)s

%(draw)s
}

static std::string lastLog;

extern "C" int run_dialog(int touch, int segaCD, int autosaveRows, int delayMs, int stepMs, const int *script,
                          int frames, int *offsets, int *finalOffset, int *fills) {
	using namespace Kyra;
	EoBCoreEngine vm;
	vm._configTouchControls = touch != 0;
	vm._configTouchRepeatDelayMs = delayMs;
	vm._configTouchRepeatStepMs = stepMs;
	vm._flags.platform = segaCD ? Common::kPlatformSegaCD : Common::kPlatformDOS;
%(keymap)s
	vm.script = script;
	vm.frames = frames;
	vm.offsets = offsets;
	touchLog.clear();

	GUI_EoB gui(&vm);
	gui._loadAutosaveRows = autosaveRows;
	vm.offsetPtr = &gui._savegameOffset;
	int result = gui.selectSaveSlotDialog(72, 14, 2);
	*finalOffset = gui._savegameOffset;
	*fills = gui.screen.fills;
	lastLog = touchLog;
	return vm.extraFrames ? -100 - vm.frame : result;
}

extern "C" const char *touch_log() { return lastLog.c_str(); }
"""

DX, DY = 72, 14
TAP, RELEASE = 199, 200 | 0x800
UP_BTN = (DX + 66, DY + 133)
DOWN_BTN = (DX + 100, DY + 133)
CANCEL = (DX + 140, DY + 133)
OFF = (DX + 60, DY + 4)  # title bar: no row, button or Cancel


def row(r):
    return (DX + 40, DY + 20 + 17 * r + 7)


def tap(pos):
    return [(TAP,) + pos + (1,), (RELEASE,) + pos + (0,)]


def hold(pos, frames):
    return [(TAP,) + pos + (1,)] + [(0,) + pos + (1,)] * (frames - 1) + [(RELEASE,) + pos + (0,)]


def key(name):
    return (KEYS[name],) + OFF + (0,)


class SaveSlotDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = GUI_EOB.read_text()
        shim = STUB % {
            "keycodes": ", ".join("KEYCODE_" + k for k in KEYS),
            "keymap": "\n".join(f"\tvm._keyMap[Common::KEYCODE_{k}] = {v};" for k, v in KEYS.items()),
            "dialog": extract(source, "int GUI_EoB::selectSaveSlotDialog(int x, int y, int id) {"),
            "highlight": extract(source, "int GUI_EoB::getHighlightSlot() {"),
            "layout": extract(source, "EoBTouch::SaveSlotLayout GUI_EoB::saveSlotTouchLayout() {"),
            "draw": extract(source, "void GUI_EoB::drawSaveSlotPageButton(const EoBTouch::SaveSlotLayout &layout, int dir, bool pressed) {"),
        }
        cls.temp = tempfile.TemporaryDirectory()
        path = Path(cls.temp.name) / "dialog.cpp"
        path.write_text(shim)
        library = Path(cls.temp.name) / "dialog.so"
        subprocess.run([shutil.which("c++") or "c++", "-std=c++11", "-Wall", "-Werror",
                        "-shared", "-fPIC", "-I", str(KYRA / "engine"), str(path),
                        "-o", str(library)], check=True)
        cls.lib = ctypes.CDLL(str(library))
        cls.lib.touch_log.restype = ctypes.c_char_p

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def run_dialog(self, frames, touch=True, sega=False, delay=350, step=250, autosave_rows=0):
        """Returns (selected row, final offset, offset at each frame, fillRect calls)."""
        flat = (ctypes.c_int * (4 * len(frames)))(*[v for f in frames for v in f])
        offsets = (ctypes.c_int * len(frames))(*([-1] * len(frames)))
        final, fills = ctypes.c_int(), ctypes.c_int()
        result = self.lib.run_dialog(int(touch), int(sega), autosave_rows, delay, step, flat, len(frames),
                                     offsets, ctypes.byref(final), ctypes.byref(fills))
        read = [o for o in offsets if o != -1]  # frames the dialog never read stay -1
        return result, final.value, read, fills.value

    def log(self):
        return self.lib.touch_log().decode().splitlines()

    def test_page_down_up_and_row_tap_selects_tapped_row(self):
        frames = tap(DOWN_BTN) + tap(DOWN_BTN) + tap(UP_BTN) + tap(row(2))
        result, offset, offsets, _ = self.run_dialog(frames)
        self.assertEqual((result, offset), (2, 6))  # slot 8
        self.assertEqual(offsets, [0, 6, 6, 12, 12, 6, 6])
        self.assertIn("eob-touch: saveslot page down press offset=0", self.log())

    def test_paging_clamps_at_both_ends(self):
        result, offset, offsets, _ = self.run_dialog(tap(UP_BTN) + tap(row(0)))
        self.assertEqual((result, offset, offsets[1]), (0, 0, 0))
        # Hold PageDown well past the end with a fast repeat.
        frames = hold(DOWN_BTN, 400) + tap(DOWN_BTN) + tap(row(5))
        result, offset, offsets, _ = self.run_dialog(frames, step=8)
        self.assertEqual((result, offset), (5, 984))  # slot 989
        self.assertEqual(max(offsets), 984)
        frames = hold(DOWN_BTN, 400) + hold(UP_BTN, 400) + tap(row(0))
        self.assertEqual(self.run_dialog(frames, step=8)[:2], (0, 0))

    def test_autosave_row_extends_paging_so_slot_989_stays_reachable(self):
        frames = hold(DOWN_BTN, 400) + tap(row(5))
        self.assertEqual(self.run_dialog(frames, step=8, autosave_rows=1)[:2], (5, 985))
        keys = [key("PAGEDOWN")] * 200 + [key("DOWN")] * 8 + [key("RETURN")]
        self.assertEqual(self.run_dialog(keys, touch=False, autosave_rows=1)[:2], (5, 985))

    def test_hold_repeats_after_delay_then_each_step(self):
        # 8 ms frames: press at 0, repeats at 352, 608 and 864 ms.
        frames = hold(DOWN_BTN, 125) + tap(row(0))
        result, offset, offsets, _ = self.run_dialog(frames)
        self.assertEqual((result, offset), (0, 24))
        self.assertEqual([i for i in range(1, len(offsets)) if offsets[i] != offsets[i - 1]],
                         [1, 45, 77, 109])
        log = self.log()
        self.assertEqual([l for l in log if "repeat" in l][-1],
                         "eob-touch: saveslot page down repeat n=3 offset=18")
        self.assertEqual(log[-1], "eob-touch: saveslot page down stop n=3 offset=24")

    def test_hold_stops_when_finger_leaves_button(self):
        frames = [(TAP,) + DOWN_BTN + (1,)] + [(0,) + row(3) + (1,)] * 120 + [(RELEASE,) + row(3) + (0,)]
        frames += [key("RETURN")]
        result, offset, _, _ = self.run_dialog(frames)
        self.assertEqual(offset, 6)
        self.assertEqual(self.log()[-1], "eob-touch: saveslot page down stop n=0 offset=6")
        self.assertEqual(result, 3)  # stock hover moved the highlight to row 3

    def test_cancel_is_unchanged(self):
        for touch in (False, True):
            self.assertEqual(self.run_dialog(tap(CANCEL), touch=touch)[:2], (6, 0), touch)

    def test_touch_off_is_stock(self):
        keys = [key("PAGEDOWN"), key("KP1"), (205,) + OFF + (0,), key("DOWN"), key("DOWN"),
                key("PAGEUP"), (203,) + OFF + (0,), key("KP7"), key("UP"), key("RETURN")]
        on, off = self.run_dialog(keys, touch=True), self.run_dialog(keys, touch=False)
        self.assertEqual(on[:3], off[:3])
        self.assertEqual(off[:2], (1, 0))
        self.assertEqual(off[2], [0, 6, 12, 13, 13, 13, 7, 6, 0, 0])
        # With touch off, the button area is inert and nothing extra is drawn.
        result, offset, _, fills = self.run_dialog(tap(DOWN_BTN) + [key("ESCAPE")], touch=False)
        self.assertEqual((result, offset, fills), (6, 0, 0))
        self.assertEqual(self.log(), [])

    def test_segacd_ignores_touch_mode(self):
        frames = tap(DOWN_BTN) + [key("ESCAPE")]
        on = self.run_dialog(frames, touch=True, sega=True)
        self.assertEqual(on, self.run_dialog(frames, touch=False, sega=True))
        self.assertEqual(on[1], 0)


if __name__ == "__main__":
    unittest.main()
