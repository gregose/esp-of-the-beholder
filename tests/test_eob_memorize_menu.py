# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the vendored EOB memorize/pray menu loop on the host with scripted input.

The test extracts GUI_EoB::runMemorizePrayMenu and GUI_EoB::mapPointToEntry
verbatim from gui_eob.cpp and compiles them against a minimal engine stub.
Each frame's checkInput() result and pointer position come from a script, so
the real menu code decides which spell each tap, click or key counts (#34).
"""

import ctypes
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KYRA = ROOT / "third_party/scummvm/engines/kyra"
GUI_EOB = KYRA / "gui/gui_eob.cpp"

# DOS game key values from KyraEngine_v1::setupKeyMap.
KEYS = {"SPACE": 61, "RETURN": 43, "UP": 96, "KP8": 96, "RIGHT": 102, "KP6": 102,
        "DOWN": 98, "KP2": 98, "KP5": 97, "LEFT": 92, "KP4": 92, "HOME": 91,
        "KP7": 91, "END": 93, "KP1": 93, "ESCAPE": 110, "MINUS": 12,
        "KP_MINUS": 105, "PLUS": 13, "KP_PLUS": 106}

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
enum Platform { kPlatformDOS, kPlatformSegaCD };
enum Language { EN_ANY, ZH_TWN };
enum KeyCode { %(keycodes)s };
struct String {
	std::string s;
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
static int lastTouchRow = -2;
inline void debugC(int, const char *, int row, int) { lastTouchRow = row; }
enum { GI_EOB1, GI_EOB2 };
enum { kRingOfWizardry = 1 };

struct Button { int id; };
struct EoBCharacter {
	int8 wisdomCur; uint8 cClass; int8 level[3];
	int8 mageSpells[80]; int8 clericSpells[80]; uint32 mageSpellsAvailableFlags;
};
struct OSystem { uint32 ms = 0; uint32 getMillis() { return ms; } void delayMillis(uint32 d) { ms += d; } };
struct SegaRenderer { template<class... A> void render(A...) {} };
struct Screen {
	enum FontId { FID_8_FNT };
	enum { CR_NO_P_CHECK = 1 };
	SegaRenderer renderer;
	template<class... A> void setCurPage(A...) {}
	template<class... A> void copyRegion(A...) {}
	template<class... A> void printShadedText(A...) {}
	template<class... A> void set16bitShadingLevel(A...) {}
	template<class... A> void sega_clearTextBuffer(A...) {}
	template<class... A> void sega_loadTextBufferToVRAM(A...) {}
	void updateScreen() {}
	SegaRenderer *sega_getRenderer() { return &renderer; }
	FontId setFont(FontId f) { return f; }
};
struct TextDisplayer { template<class... A> void printShadedText(A...) {} };
struct GuiSettings { struct { int guiColorLightBlue, fill, guiColorBlack; } colors; };
struct Flags { Common::Platform platform; Common::Language lang; };

struct EoBCoreEngine {
	EoBCharacter _characters[6];
	uint8 _numSpellsMage[64], _numSpellsCleric[64], _numSpellsWisAdj[64], _numSpellsPal[64];
	uint8 _spellLevelsMage[40], _spellLevelsCleric[40];
	int _spellLevelsMageSize = 32, _spellLevelsClericSize = 32;
	const char *const *_menuStringsMgc;
	std::map<int, int16> _keyMap;
	bool _configTouchControls = false;
	Screen::FontId _conFont = Screen::FID_8_FNT;
	Flags _flags = { Common::kPlatformDOS, Common::EN_ANY };
	GuiSettings _gui = {};
	OSystem sys;
	OSystem *_system = &sys;
	TextDisplayer txt;
	TextDisplayer *_txt = &txt;
	Button buttons[16];
	const int *script = nullptr;
	int frames = 0, frame = 0, extraFrames = 0;
	Common::Point mouse = Common::Point(300, 190);

	const Flags &gameFlags() const { return _flags; }
	int game() const { return GI_EOB1; }
	int getCharacterLevelIndex(int type, int) const { return type == 1 ? 0 : -1; }
	bool checkInventoryForRings(int, int) const { return false; }
	const GuiSettings *guiSettings() const { return &_gui; }
	bool shouldQuit() const { return extraFrames > 4; }
	void delayUntil(uint32) {}
	void removeInputTop() {}
	void gui_drawAllCharPortraitsWithStats() {}
	void gui_drawCharPortraitWithStats(int) {}
	bool posWithinRect(int x, int y, int x1, int y1, int x2, int y2) const {
		return !(x < x1 || x > x2 || y < y1 || y > y2);
	}
	Button *gui_getButton(Button *list, int id) { (void)list; return &buttons[id & 0x0F]; }
	Common::Point getMousePos() const { return mouse; }
	// One scripted (input, x, y) triple per menu frame. The pointer moves to
	// the frame's position before the menu reads input, as a touch tap does.
	int checkInput(Button *, bool, int) {
		if (frame >= frames) {
			++extraFrames;
			return 0;
		}
		const int *f = script + frame++ * 3;
		mouse = Common::Point(f[1], f[2]);
		return f[0];
	}
};

class GUI_EoB {
public:
	EoBCoreEngine *_vm;
	Screen screen;
	Screen *_screen = &screen;
	int8 assigned[72];
	int8 *_numAssignedSpellsOfType = assigned;
	uint8 _numPages = 8, _numVisPages = 5;
	uint32 _clericSpellAvltyFlags = 0, _paladinSpellAvltyFlags = 0;
	bool _needRest = false;

	explicit GUI_EoB(EoBCoreEngine *vm) : _vm(vm) {}
	void runMemorizePrayMenu(int charIndex, int spellType);
	int mapPointToEntry(const Common::Point &p) const;
	void memorizePrayMenuPrintString(int, int, int, bool, bool) {}
	void initMemorizePrayMenu(int) {}
	Button *initMenu(int) { return _vm->buttons; }
	void drawMenuButton(Button *, bool, bool, bool) {}
	void updateBoxFrameHighLight(int) {}
	void releaseButtons(Button *) {}
};

%(menu)s

%(map_point)s
}

static const char *const menuStrings[] = { "", "%%d of %%d" };

extern "C" int run_menu(int touch, int segaCD, const int *script, int frames, int *counts) {
	using namespace Kyra;
	EoBCoreEngine vm = {};
	vm._configTouchControls = touch != 0;
	vm._flags.platform = segaCD ? Common::kPlatformSegaCD : Common::kPlatformDOS;
	vm._menuStringsMgc = menuStrings;
%(keymap)s
	// Level 1 mage: page 1 lists spells 1-4 with 5 slots, page 2 spells 5-6 with 2.
	vm._numSpellsMage[0] = 5;
	vm._numSpellsMage[1] = 2;
	for (int i = 0; i < 4; i++)
		vm._spellLevelsMage[i] = 1;
	vm._spellLevelsMage[4] = vm._spellLevelsMage[5] = 2;
	vm._characters[0].level[0] = 1;
	vm._characters[0].wisdomCur = 12;
	vm._characters[0].mageSpellsAvailableFlags = 0x3F;
	vm.script = script;
	vm.frames = frames;

	GUI_EoB gui(&vm);
	gui.runMemorizePrayMenu(0, 0);

	memset(counts, 0, 7 * sizeof(int));
	for (int i = 0; i < 80; i++) {
		int s = vm._characters[0].mageSpells[i];
		if (s)
			counts[s < 0 ? -s : s]++;
	}
	return vm.frame == frames && vm.extraFrames == 0;
}

extern "C" int last_touch_row() { return Kyra::lastTouchRow; }
"""

LIST, CLEAR, EXIT, TAB = 0x8019, 0x8017, 0x8018, 0x801A
SEGA_OFFSET = 4  # SegaCD buttonStart is 0x801B instead of 0x8017.
OFF_LIST = (300, 190)


def extract(source, signature):
    start = source.index(signature)
    depth, i, quote = 0, source.index("{", start), None
    while True:
        c = source[i]
        if quote:
            if c == "\\":
                i += 1
            elif c == quote:
                quote = None
        elif c in "\"'":
            quote = c
        elif source.startswith("//", i):
            i = source.index("\n", i)
        elif c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return source[start:i + 1]
        i += 1


def row(r, x=40):
    return (x, 50 + 9 * r + 4)


def tap(r, x=40):
    return (LIST,) + row(r, x)


def idle(pos):
    return (0,) + pos


def key(name):
    return (KEYS[name],) + OFF_LIST


def button(id_):
    return (id_,) + OFF_LIST


class MemorizeMenuTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = GUI_EOB.read_text()
        keycodes = ", ".join("KEYCODE_" + k for k in KEYS)
        keymap = "\n".join(f"\tvm._keyMap[Common::KEYCODE_{k}] = {v};" for k, v in KEYS.items())
        shim = STUB % {
            "keycodes": keycodes,
            "keymap": keymap,
            "menu": extract(source, "void GUI_EoB::runMemorizePrayMenu(int charIndex, int spellType) {"),
            "map_point": extract(source, "int GUI_EoB::mapPointToEntry(const Common::Point &p) const {"),
        }
        cls.temp = tempfile.TemporaryDirectory()
        path = Path(cls.temp.name) / "menu.cpp"
        path.write_text(shim)
        library = Path(cls.temp.name) / "menu.so"
        subprocess.run([shutil.which("c++") or "c++", "-std=c++11", "-Wall", "-Werror",
                        "-shared", "-fPIC", "-I", str(KYRA / "engine"), str(path),
                        "-o", str(library)], check=True)
        cls.lib = ctypes.CDLL(str(library))

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def run_menu(self, frames, touch=True, sega=False):
        if sega:
            frames = [((f[0] + SEGA_OFFSET) if f[0] & 0x8000 else f[0],) + f[1:] for f in frames]
            exit_frame = (EXIT + SEGA_OFFSET,) + OFF_LIST
        else:
            exit_frame = button(EXIT)
        frames = list(frames) + [exit_frame]
        flat = (ctypes.c_int * (3 * len(frames)))(*[v for f in frames for v in f])
        counts = (ctypes.c_int * 7)()
        ok = self.lib.run_menu(int(touch), int(sega), flat, len(frames), counts)
        self.assertTrue(ok, "menu did not exit on the scripted EXIT frame")
        return list(counts)[1:]

    def tap_a_b_b(self):
        # Greg's report: tap spell A (row 1), then B (row 3) twice. Between
        # taps the pointer rests where the finger lifted, as on the device.
        return [tap(1), idle(row(1)), tap(3), idle(row(3)), tap(3), idle(row(3))]

    def test_stock_menu_counts_previously_tapped_spell(self):
        # Touch mode off is stock behavior and reproduces #34 in the real loop:
        # the first tap counts the default row 0 and B's first tap counts A.
        self.assertEqual(self.run_menu(self.tap_a_b_b(), touch=False), [1, 1, 0, 1, 0, 0])

    def test_touch_tap_counts_the_tapped_spell(self):
        self.assertEqual(self.run_menu(self.tap_a_b_b()), [0, 1, 0, 2, 0, 0])
        self.assertEqual(self.lib.last_touch_row(), 3)

    def test_touch_back_to_back_taps_without_hover_frames(self):
        self.assertEqual(self.run_menu([tap(2), tap(0), tap(2)]), [1, 0, 2, 0, 0, 0])

    def test_touch_tap_off_listed_spells_counts_nothing(self):
        frames = [tap(4), tap(7), tap(1, x=4), (LIST, 40, 123), tap(5)]
        self.assertEqual(self.run_menu(frames), [0] * 6)
        self.assertEqual(self.lib.last_touch_row(), -1)

    def test_touch_tap_respects_free_slots(self):
        frames = [tap(0)] * 3 + [tap(1)] * 3
        self.assertEqual(self.run_menu(frames), [3, 2, 0, 0, 0, 0])

    def test_mouse_hover_then_click_is_unchanged(self):
        frames = [idle(row(2)), idle(row(2)), tap(2), idle(row(0)), idle(row(0)), tap(0)]
        for touch in (False, True):
            self.assertEqual(self.run_menu(frames, touch=touch), [1, 0, 1, 0, 0, 0], touch)

    def test_keys_tabs_clear_and_exit_are_unchanged(self):
        frames = [key("DOWN"), key("KP2"), key("PLUS"), key("KP_PLUS"), key("MINUS"),
                  key("UP"), key("SPACE"), key("END"), key("RETURN"), key("HOME"),
                  key("KP5"), key("KP_MINUS"),
                  key("RIGHT"), key("KP_PLUS"), key("DOWN"), key("KP_PLUS"), button(CLEAR),
                  key("KP2"), key("PLUS"), key("LEFT"), key("KP6"), key("KP1"),
                  key("RETURN"), button(TAB), key("KP8"), key("PLUS")]
        expected = [0, 1, 1, 2, 1, 1]
        for touch in (False, True):
            self.assertEqual(self.run_menu(frames, touch=touch), expected, touch)
        # ESC leaves the menu like EXIT; nothing after it is read.
        esc = [key("KP7"), key("PLUS"), key("ESCAPE")]
        self.assertEqual(self.run_menu_without_exit(esc), [1, 0, 0, 0, 0, 0])

    def run_menu_without_exit(self, frames):
        flat = (ctypes.c_int * (3 * len(frames)))(*[v for f in frames for v in f])
        counts = (ctypes.c_int * 7)()
        self.assertTrue(self.lib.run_menu(1, 0, flat, len(frames), counts))
        return list(counts)[1:]

    def test_segacd_ignores_touch_mode(self):
        frames = self.tap_a_b_b()
        self.assertEqual(self.run_menu(frames, touch=True, sega=True),
                         self.run_menu(frames, touch=False, sega=True))


if __name__ == "__main__":
    unittest.main()
