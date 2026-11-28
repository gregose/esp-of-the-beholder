# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the vendored EOB Yes/No confirmation on the host with scripted input.

The test extracts GUI_EoB::confirmDialogue2 verbatim from gui_eob.cpp, the
dialog behind EOB1's save-overwrite prompt, and compiles it against a minimal
engine stub. Each frame's checkInput() result and pointer position come from
a script, so the real dialog code decides which button each tap, click or key
registers (#52).
"""

import ctypes
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KYRA = ROOT / "third_party/scummvm/engines/kyra"
GUI_EOB = KYRA / "gui/gui_eob.cpp"

# DOS game key values from KyraEngine_v1::setupKeyMap.
KEYS = {"SPACE": 61, "RETURN": 43, "LEFT": 92, "KP4": 92, "RIGHT": 102,
        "KP6": 102, "n": 51, "y": 22}

STUB = r"""
#include <map>

typedef short int16;
typedef unsigned int uint32;

namespace Common {
struct Point { int16 x, y; Point(int px = 0, int py = 0) : x(px), y(py) {} };
enum Platform { kPlatformDOS, kPlatformPC98 };
enum KeyCode { %(keycodes)s };
}

namespace Kyra {
enum { kDebugLevelTouch = 1 };
static int touchLogs = 0;
inline void debugC(int, const char *, int, int) { ++touchLogs; }

struct Font { enum { kStyleFat = 1 }; };
struct ScreenDim { int sx, sy, w, h; };
struct OSystem { uint32 ms = 0; uint32 getMillis() { return ms; } void delayMillis(uint32 d) { ms += d; } };
struct Screen {
	enum FontId { FID_8_FNT };
	enum { CR_NO_P_CHECK = 1 };
	// Dialog box: Yes spans x 88-120, No x 200-232, both y 129-143.
	ScreenDim dim = { 10, 100, 20, 50 };
	const ScreenDim *_curDim = &dim;
	int curDimIndex() const { return 0; }
	void setScreenDim(int) {}
	FontId setFont(FontId f) { return f; }
	int setFontStyles(FontId, int s) { return s; }
	int getTextWidth(const char *) const { return 16; }
	template<class... A> void printShadedText(A...) {}
	template<class... A> void copyRegion(A...) {}
	void updateScreen() {}
};
struct GuiSettings { struct { int guiColorLightRed, guiColorWhite, guiColorBlack; } colors; };
struct Flags { Common::Platform platform; bool use16ColorMode; };

struct EoBCoreEngine {
	std::map<int, int> _keyMap;
	bool _configTouchControls = false;
	const char *_menuYesNoStrings[2] = { "YES", "NO" };
	Flags _flags = { Common::kPlatformDOS, false };
	GuiSettings _gui = {};
	OSystem sys;
	OSystem *_system = &sys;
	const int *script = nullptr;
	int frames = 0, frame = 0, extraFrames = 0;
	Common::Point mouse;

	const Flags &gameFlags() const { return _flags; }
	const GuiSettings *guiSettings() const { return &_gui; }
	bool shouldQuit() const { return extraFrames > 0; }
	void delayUntil(uint32) {}
	void removeInputTop() {}
	bool posWithinRect(int x, int y, int x1, int y1, int x2, int y2) const {
		return !(x < x1 || x > x2 || y < y1 || y > y2);
	}
	Common::Point getMousePos() const { return mouse; }
	// One scripted (input, x, y) triple per dialog frame. Polling input moves
	// the pointer to the frame's position, as a touch tap's warp does.
	int checkInput(void *, bool, int) {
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
	Screen::FontId _menuFont = Screen::FID_8_FNT;
	int _dlgButtonHeight2 = 14, _dlgButtonLabelYOffs = 3;

	explicit GUI_EoB(EoBCoreEngine *vm) : _vm(vm) {}
	bool confirmDialogue2(int dim, int id, int deflt);
	void drawTextBox(int, int) {}
	void drawMenuButtonBox(int, int, int, int, bool, bool) {}
};

%(dialog)s
}

// Returns 1 for Yes, 0 for No, -1 if the script ran out first. *used is the
// number of scripted frames the dialog read.
extern "C" int run_dialog(int touch, int startX, int startY, const int *script, int frames, int *used) {
	using namespace Kyra;
	EoBCoreEngine vm;
	vm._configTouchControls = touch != 0;
%(keymap)s
	vm.mouse = Common::Point(startX, startY);
	vm.script = script;
	vm.frames = frames;
	GUI_EoB gui(&vm);
	bool yes = gui.confirmDialogue2(11, 55, 1);
	*used = vm.frame;
	return vm.extraFrames ? -1 : yes;
}

extern "C" int touch_logs() { return Kyra::touchLogs; }
"""

YES, NO = (104, 136), (216, 136)
OFF = (160, 60)
LDOWN, LUP, RDOWN = 199, 200 | 0x800, 201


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


def tap(pos, down=LDOWN):
    # A finger press then lift at the same spot, one event per frame.
    return [(down,) + pos, (LUP,) + pos]


def idle(pos):
    return (0,) + pos


def key(name):
    return (KEYS[name],) + OFF


class ConfirmDialogueTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = GUI_EOB.read_text()
        shim = STUB % {
            "keycodes": ", ".join("KEYCODE_" + k for k in KEYS),
            "keymap": "\n".join(f"\tvm._keyMap[Common::KEYCODE_{k}] = {v};" for k, v in KEYS.items()),
            "dialog": extract(source, "bool GUI_EoB::confirmDialogue2(int dim, int id, int deflt) {"),
        }
        cls.temp = tempfile.TemporaryDirectory()
        path = Path(cls.temp.name) / "dialog.cpp"
        path.write_text(shim)
        library = Path(cls.temp.name) / "dialog.so"
        subprocess.run([shutil.which("c++") or "c++", "-std=c++11", "-Wall", "-Werror",
                        "-shared", "-fPIC", str(path), "-o", str(library)], check=True)
        cls.lib = ctypes.CDLL(str(library))

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def run_dialog(self, frames, touch=True, start=OFF):
        """Return (answer, frames read); answer is 'yes', 'no' or None."""
        flat = (ctypes.c_int * (3 * len(frames) + 1))(*[v for f in frames for v in f])
        used = ctypes.c_int()
        result = self.lib.run_dialog(int(touch), start[0], start[1], flat, len(frames), ctypes.byref(used))
        return {1: "yes", 0: "no", -1: None}[result], used.value

    def taps(self, *targets):
        frames = []
        for t in targets:
            frames += tap(t) + [idle(t)]
        return frames

    def test_stock_dialog_registers_previously_pointed_button(self):
        # Touch mode off is stock behavior and reproduces Greg's report: the
        # pointer starts off both buttons (where the save slot was tapped), so
        # the first tap only moves the highlight and the second registers it.
        self.assertEqual(self.run_dialog(self.taps(NO, YES), touch=False)[0], "no")
        self.assertEqual(self.run_dialog(self.taps(NO, NO), touch=False), ("no", 4))
        self.assertEqual(self.run_dialog(self.taps(YES, YES), touch=False), ("yes", 4))
        self.assertEqual(self.run_dialog(self.taps(YES, NO), touch=False)[0], "yes")

    def test_touch_first_tap_registers_tapped_button(self):
        cases = {(YES, NO): "yes", (NO, YES): "no", (NO, NO): "no", (YES, YES): "yes"}
        for targets, expected in cases.items():
            self.assertEqual(self.run_dialog(self.taps(*targets)), (expected, 1), targets)
        # The same holds when the pointer starts on the other button.
        self.assertEqual(self.run_dialog(self.taps(NO), start=YES), ("no", 1))
        self.assertEqual(self.run_dialog(self.taps(YES), start=NO), ("yes", 1))
        self.assertEqual(self.run_dialog(tap(NO, RDOWN), start=YES), ("no", 1))
        self.assertGreater(self.lib.touch_logs(), 0)

    def test_touch_tap_off_both_buttons_is_ignored(self):
        self.assertEqual(self.run_dialog(self.taps(OFF, YES), start=NO), ("yes", 4))
        self.assertEqual(self.run_dialog(self.taps((140, 136)), start=YES), (None, 3))

    def test_mouse_hover_then_click_is_unchanged(self):
        frames = [idle(YES), idle(NO), idle(NO), (LDOWN,) + NO]
        for touch in (False, True):
            self.assertEqual(self.run_dialog(frames, touch=touch), ("no", 4), touch)

    def test_keys_are_unchanged(self):
        cases = [([key("y")], "yes"), ([key("n")], "no"), ([key("RETURN")], "yes"),
                 ([key("RIGHT"), key("SPACE")], "no"), ([key("KP4"), key("KP6"), key("RETURN")], "yes"),
                 ([key("LEFT"), key("RETURN")], "no")]
        for frames, expected in cases:
            for touch in (False, True):
                self.assertEqual(self.run_dialog(frames, touch=touch), (expected, len(frames)), (frames, touch))


if __name__ == "__main__":
    unittest.main()
