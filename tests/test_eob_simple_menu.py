# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the vendored EOB simple menu on the host with scripted input.

The test extracts GUI_EoB::simpleMenu_process verbatim from gui_eob.cpp, the
helper behind EOB1 character creation (race/sex, class, alignment), the EOB1
title menu and the EOB2 main and utility menus, and compiles it against a
minimal engine stub. Each frame's checkInput() result and pointer position
come from a script, so the real menu code decides which row is highlighted
and which row a tap, click or key selects (#61).
"""

import ctypes
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests.test_eob_confirm_dialogue import extract

ROOT = Path(__file__).resolve().parents[1]
GUI_EOB = ROOT / "third_party/scummvm/engines/kyra/gui/gui_eob.cpp"

KEYS = ["RETURN", "SPACE", "KP5", "HOME", "KP7", "PAGEUP", "KP9", "END", "KP1",
        "PAGEDOWN", "KP3", "UP", "KP8", "DOWN", "KP2", "LEFT", "KP4", "RIGHT", "KP6"]
KEY = {name: 10 + i for i, name in enumerate(KEYS)}

STUB = r"""
#include <map>

typedef int int32;
typedef unsigned int uint32;

namespace Common {
struct Point {
	int x, y;
	Point(int px = 0, int py = 0) : x(px), y(py) {}
	Point operator+(const Point &o) const { return Point(x + o.x, y + o.y); }
};
enum Platform { kPlatformDOS, kPlatformSegaCD };
enum KeyCode { %(keycodes)s };
}

#define ARRAYSIZE(a) ((int)(sizeof(a) / sizeof((a)[0])))

namespace Kyra {
enum { kDebugLevelTouch = 1 };
static int touchLogs = 0;
inline void debugC(int, const char *, int) { ++touchLogs; }

struct Renderer { void render(int, int, int, int, int) {} };
struct Screen {
	Renderer renderer;
	Renderer *sega_getRenderer() { return &renderer; }
	void updateScreen() {}
};
struct GuiSettings { struct { int guiColorWhite; } colors; };
struct Flags { Common::Platform platform; };

struct EoBCoreEngine {
	std::map<int, int> _keyMap;
	bool _configTouchControls = false;
	Flags _flags = { Common::kPlatformDOS };
	GuiSettings _gui = {};
	const int *script = nullptr;
	int frame = 0;
	Common::Point mouse;

	const Flags &gameFlags() const { return _flags; }
	const GuiSettings *guiSettings() const { return &_gui; }
	void removeInputTop() {}
	Common::Point getMousePos() const { return mouse; }
	// One scripted (input, x, y) triple per menu frame. Polling input moves
	// the pointer to the frame's position, as a touch tap's warp does.
	int checkInput(void *, bool, int) {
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
	// Four rows, 10 pixels high, at x 40-139 and y 100-139.
	int _menuCur = 0, _menuNumItems = 4, _menuLastInFlags = 0, _menuHighlightColor = 1;
	int _menuLines[2] = { 4, 0 };
	Common::Point _menuPoint = Common::Point(40, 100);
	int highlighted = 0;

	explicit GUI_EoB(EoBCoreEngine *vm) : _vm(vm) {}
	int simpleMenu_process(int sd, const char *const *strings, void *b, int32 menuItemsMask, int itemOffset);
	int simpleMenu_getMouseItem(int) {
		Common::Point p = _vm->getMousePos();
		if (p.x < 40 || p.x >= 140 || p.y < 100 || p.y >= 100 + 10 * _menuNumItems)
			return -1;
		return (p.y - 100) / 10;
	}
	int simpleMenu_getMenuItem(int index, int32, int) { return index; }
	Common::Point simpleMenu_getTextPoint(int num) { return Common::Point(0, num * 10); }
	void simpleMenu_printButton(int, int num, const char *, bool isHighlight, bool) {
		if (isHighlight)
			highlighted = num;
	}
	void simpleMenu_flashSelection(const char *, int, int, int, int, int) {}
};

%(process)s
}

// Opens a fresh menu focused on row 0, as simpleMenu_setup does, and runs one
// menu frame per scripted triple. Per frame, highlight[] gets the drawn
// highlight and results[] the selected row or -1.
extern "C" void run_menu(int touch, const int *script, int frames, int *highlight, int *results) {
	using namespace Kyra;
	static const char *const strings[] = { "A", "B", "C", "D" };
	EoBCoreEngine vm;
	vm._configTouchControls = touch != 0;
%(keymap)s
	vm.script = script;
	GUI_EoB gui(&vm);
	for (int i = 0; i < frames; ++i) {
		results[i] = gui.simpleMenu_process(1, strings, 0, -1, 0);
		highlight[i] = gui.highlighted;
	}
}

extern "C" int touch_logs() { return Kyra::touchLogs; }
"""

LDOWN, LUP, RDOWN = 199, 200 | 0x800, 201


def row(n):
    return (90, 105 + 10 * n)


GAP = (20, 115)


def idle(pos):
    return (0,) + pos


def key(name):
    return (KEY[name],) + row(1)


class SimpleMenuTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = GUI_EOB.read_text()
        shim = STUB % {
            "keycodes": ", ".join("KEYCODE_" + k for k in KEYS),
            "keymap": "\n".join(f"\tvm._keyMap[Common::KEYCODE_{k}] = {v};" for k, v in KEY.items()),
            "process": extract(source, "int GUI_EoB::simpleMenu_process(int sd, const char *const *strings, void *b, int32 menuItemsMask, int itemOffset) {"),
        }
        cls.temp = tempfile.TemporaryDirectory()
        path = Path(cls.temp.name) / "menu.cpp"
        path.write_text(shim)
        library = Path(cls.temp.name) / "menu.so"
        subprocess.run([shutil.which("c++") or "c++", "-std=c++11", "-Wall", "-Werror",
                        "-Wno-unused-parameter", "-shared", "-fPIC", str(path), "-o", str(library)],
                       check=True)
        cls.lib = ctypes.CDLL(str(library))

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def run_menu(self, frames, touch=True):
        """Return per-frame (highlighted rows, selected rows or None)."""
        n = len(frames)
        flat = (ctypes.c_int * (3 * n))(*[v for f in frames for v in f])
        highlight, results = (ctypes.c_int * n)(), (ctypes.c_int * n)()
        self.lib.run_menu(int(touch), flat, n, highlight, results)
        return list(highlight), [None if r == -1 else r for r in results]

    # A tap on the previous screen selected row 2's position. Its lift and the
    # idle frames that follow reach the new menu with the pointer parked there.
    PARKED = [(LUP,) + row(2)] + [idle(row(2))] * 5

    def test_stock_parked_pointer_highlights_untouched_row(self):
        # Touch mode off is stock behavior and reproduces Greg's report.
        highlight, results = self.run_menu(self.PARKED, touch=False)
        self.assertEqual(highlight[-1], 2)
        self.assertEqual(results, [None] * len(self.PARKED))

    def test_touch_parked_pointer_leaves_focus_alone(self):
        highlight, results = self.run_menu(self.PARKED)
        self.assertEqual(highlight, [0] * len(self.PARKED))
        self.assertEqual(results, [None] * len(self.PARKED))

    def test_touch_contact_held_across_transition_is_ignored(self):
        # The finger stays down into the new menu, slides over rows, then lifts.
        frames = [idle(row(2)), idle(row(3)), idle(row(1)), (LUP,) + row(1), idle(row(1))]
        highlight, results = self.run_menu(frames)
        self.assertEqual(highlight, [0] * len(frames))
        self.assertEqual(results, [None] * len(frames))

    def test_touch_fresh_tap_selects_on_first_try(self):
        for target in (3, 2, 1):
            for down in (LDOWN, RDOWN):
                frames = self.PARKED + [(down,) + row(target)]
                highlight, results = self.run_menu(frames)
                self.assertEqual((highlight[-1], results[-1]), (target, target), (target, down))
                self.assertEqual(results[:-1], [None] * len(self.PARKED))
        self.assertGreater(self.lib.touch_logs(), 0)

    def test_touch_tap_off_rows_does_nothing(self):
        frames = self.PARKED + [(LDOWN,) + GAP, (LUP,) + GAP, (LDOWN,) + row(1)]
        highlight, results = self.run_menu(frames)
        self.assertEqual(highlight[-2], 0)
        self.assertEqual(results, [None] * (len(frames) - 1) + [1])

    def test_touch_keyboard_navigation_ignores_parked_pointer(self):
        cases = [(["DOWN", "DOWN", "RETURN"], 2), (["UP", "SPACE"], 3), (["END", "KP8", "KP5"], 2),
                 (["RETURN"], 0), (["RIGHT", "LEFT", "RETURN"], 0)]
        for keys, expected in cases:
            frames = self.PARKED + [key(k) for k in keys]
            highlight, results = self.run_menu(frames)
            self.assertEqual((highlight[-1], results[-1]), (expected, expected), keys)

    def test_mouse_hover_and_click_are_unchanged_without_touch(self):
        frames = [idle(row(1)), idle(row(3)), (LDOWN,) + row(3)]
        highlight, results = self.run_menu(frames, touch=False)
        self.assertEqual(highlight, [1, 3, 3])
        self.assertEqual(results, [None, None, 3])


if __name__ == "__main__":
    unittest.main()
