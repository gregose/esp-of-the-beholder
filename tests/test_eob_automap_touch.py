# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the vendored EOB automap screen loop on the host with scripted input.

The test extracts EoBCoreEngine::clickedAutomap verbatim from automap_eob.cpp
and compiles it with the real eob_touch.h against a minimal engine and
automap stub. Each frame's checkInput() result and pointer position come from
a script, so the real loop decides what each tap or key does (#70). The stub
automap hit-tests with the real button geometry for a 1280x720 overlay but
draws nothing; drawing, the backend touch path and the compass button list
are not covered here.
"""

import ctypes
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KYRA = ROOT / "third_party/scummvm/engines/kyra"
AUTOMAP = KYRA / "gui/automap_eob.cpp"

# Any distinct values work: the stub installs this key map.
KEYS = {"ESCAPE": 110, "TAB": 16, "UP": 96, "DOWN": 98}

STUB = r"""
#include <map>
#include "eob_touch.h"

typedef unsigned char uint8;
typedef signed char int8;
typedef unsigned short uint16;
typedef unsigned int uint32;
typedef unsigned int uint;

namespace Common {
enum Platform { kPlatformDOS, kPlatformSegaCD };
enum KeyCode { %(keycodes)s };
struct EventManager {
	enum { LBUTTON = 1 };
	int buttons = 0;
	int getButtonState() const { return buttons; }
};
}

namespace Kyra {
enum { kDebugLevelTouch = 1 };
enum { GI_EOB1 = 1, GI_EOB2 = 2 };
static int touchLogs = 0;
template<class... A> void debugC(int, const char *, A...) { ++touchLogs; }

struct ScreenDim { int sx, sy, w, h; };
struct Screen { enum { CR_NO_P_CHECK = 1 }; };
struct Screen_EoB : Screen {
	enum { kCampMenuBackupPage = 10 };
	ScreenDim dim = { 0, 0, 22, 120 };
	template<class... A> void copyRegion(A...) {}
	void setCurPage(int) {}
	const ScreenDim *getScreenDim(int) const { return &dim; }
	void updateScreen() {}
	void sega_selectPalette(int, int, bool) {}
};
struct TextDisplayer { void removePageBreakFlag() {} };
struct Button { int arg; };
struct Character { int damageTaken; int slotStatus[2]; };
struct Flags { Common::Platform platform; int gameID; };

struct OSystem {
	uint32 ms = 0;
	bool overlay = false;
	uint32 getMillis() { return ms++; }
	int getOverlayWidth() const { return 1280; }
	int getOverlayHeight() const { return 720; }
	void showOverlay() { overlay = true; }
	void hideOverlay() { overlay = false; }
	bool isOverlayVisible() const { return overlay; }
};

// Records what the loop asks of the map; hit-tests with the real geometry of
// a 1280x720 overlay (20-pixel frame) when touch controls are on.
struct Automap {
	bool touch = false;
	uint enabled = 0;
	int pressed = -1;
	int draws = 0;
	int lastDrawLevel = 0;
	void markSeen(int, int) {}
	void markVisited(int) {}
	void setTouchControls(bool t) { touch = t; }
	int touchButtonAt(int x, int y) const {
		if (!touch)
			return EoBTouch::kAutomapButtonNone;
		EoBTouch::Area b[EoBTouch::kNumAutomapButtons];
		EoBTouch::automapButtons(20, 20, EoBTouch::automapColumnWidth(1280), 680, b);
		return EoBTouch::automapButtonAt(b, x, y);
	}
	void setTouchButtonState(uint mask, int p, bool) { enabled = mask; pressed = p; }
	void draw(int level, uint16, int8) { ++draws; lastDrawLevel = level; }
	void drawPartyIcon(uint16, int8) {}
};

struct EoBCoreEngine {
	std::map<int, int> _keyMap;
	bool _configTouchControls = false;
	Flags _flags = { Common::kPlatformDOS, GI_EOB1 };
	OSystem sys;
	OSystem *_system = &sys;
	Screen_EoB scr;
	Screen_EoB *_screen = &scr;
	TextDisplayer text;
	Automap map;
	Automap *_automap = &map;
	Character _characters[6] = {};
	int _currentLevel = 2, _currentSub = 0;
	uint16 _currentBlock = 555;
	int _currentDirection = 1;
	uint32 _hasTempDataFlags = 0;
	uint32 _restPartyElapsedTime = 0;
	int _mouseX = 0, _mouseY = 0;
	Common::EventManager events;
	Common::EventManager *_eventMan = &events;
	int loads = 0, scenes = 0, mouseSets = 0, mouseSetX = -1, mouseSetY = -1;
	const int *script = nullptr;
	int frames = 0, frame = 0, extraFrames = 0;

	TextDisplayer *txt() { return &text; }
	void gui_updateControls() {}
	void removeInputTop() {}
	void disableSysTimer(int) {}
	void enableSysTimer(int) {}
	void advanceTimers(uint32) {}
	bool testCharacter(int, int) const { return false; }
	void gui_drawCharPortraitWithStats(int) {}
	void gui_drawAllCharPortraitsWithStats(bool) {}
	void gui_setupPlayFieldHelperPages(bool) {}
	void setLevelPalettes(int) {}
	void completeDoorOperations() {}
	void generateTempData() {}
	void loadLevel(int level, int sub) { _currentLevel = level; _currentSub = sub; ++loads; }
	void drawScene(int) { ++scenes; }
	void checkPartyStatus(bool) {}
	void delayUntil(uint32, bool, bool, bool) {}
	void setMousePos(int x, int y) { ++mouseSets; mouseSetX = x; mouseSetY = y; }
	bool shouldQuit() const { return extraFrames > 0; }
	// One scripted (input, x, y) triple per map frame; the pointer follows it.
	// Like KyraEngine_v1::checkInput() with no button list, a left-button
	// release moves the pointer but returns 0: GUI_EoB::processButtonList
	// drops releases flagged 0x800 when it has no buttons to test.
	int checkInput(void *, bool, int) {
		if (frame >= frames) {
			++extraFrames;
			return 0;
		}
		const int *f = script + frame++ * 3;
		if (f[0] == 199 || f[0] == (200 | 0x800)) {
			_mouseX = f[1];
			_mouseY = f[2];
			events.buttons = f[0] == 199 ? Common::EventManager::LBUTTON : 0;
		}
		return f[0] == (200 | 0x800) ? 0 : f[0];
	}
	int clickedAutomap(Button *button);
};

%(loop)s
}

// state: level, sub, block, direction, draws, last drawn level, loads,
// scenes, mouse sets, mouse x, mouse y, frames read, enabled mask, setTouch
extern "C" int run_map(int touch, unsigned visited, int level, const int *script, int frames, int *state) {
	using namespace Kyra;
	EoBCoreEngine vm;
	vm._configTouchControls = touch != 0;
%(keymap)s
	vm._hasTempDataFlags = visited;
	vm._currentLevel = level;
	vm._mouseX = 120;
	vm._mouseY = 140;
	vm.script = script;
	vm.frames = frames;
	Button b = { 0 };
	vm.clickedAutomap(&b);
	int out[] = { vm._currentLevel, vm._currentSub, vm._currentBlock, vm._currentDirection,
		vm.map.draws, vm.map.lastDrawLevel, vm.loads, vm.scenes, vm.mouseSets, vm.mouseSetX,
		vm.mouseSetY, vm.frame, (int)vm.map.enabled, vm.map.touch };
	for (int i = 0; i < 14; ++i)
		state[i] = out[i];
	return vm.extraFrames ? -1 : 0;
}
"""

FIELDS = ("level", "sub", "block", "direction", "draws", "drawn", "loads", "scenes",
          "mouse_sets", "mouse_x", "mouse_y", "used", "enabled", "touch")
LDOWN, LUP = 199, 200 | 0x800
# Button centres for a 1280x720 overlay (see test_eob_touch.py for geometry).
UP, DOWN, BACK = (91, 91), (91, 222), (91, 629)
MAP = (700, 360)
UP_BIT, DOWN_BIT, BACK_BIT = 1, 2, 4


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


def tap(pos, release=None):
    return [(LDOWN,) + pos, (LUP,) + (release or pos)]


def key(name):
    return [(KEYS[name],) + MAP]


class AutomapTouchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        shim = STUB % {
            "keycodes": ", ".join("KEYCODE_" + k for k in KEYS),
            "keymap": "\n".join(f"\tvm._keyMap[Common::KEYCODE_{k}] = {v};" for k, v in KEYS.items()),
            "loop": extract(AUTOMAP.read_text(), "int EoBCoreEngine::clickedAutomap(Button *button) {"),
        }
        cls.temp = tempfile.TemporaryDirectory()
        path = Path(cls.temp.name) / "automap.cpp"
        path.write_text(shim)
        library = Path(cls.temp.name) / "automap.so"
        subprocess.run([shutil.which("c++") or "c++", "-std=c++11", "-Wall", "-Werror",
                        "-shared", "-fPIC", "-I", str(KYRA / "engine"), str(path),
                        "-o", str(library)], check=True)
        cls.lib = ctypes.CDLL(str(library))

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def run_map(self, frames, touch=True, visited=0b111, level=2):
        """Return the end state; 'closed' is False if the map was still open."""
        flat = (ctypes.c_int * (3 * len(frames) + 1))(*[v for f in frames for v in f])
        state = (ctypes.c_int * len(FIELDS))()
        result = self.lib.run_map(int(touch), visited, level, flat, len(frames), state)
        out = dict(zip(FIELDS, state))
        out["closed"] = result == 0
        return out

    def assert_restored(self, s, level=2):
        self.assertTrue(s["closed"])
        self.assertEqual((s["level"], s["sub"], s["block"], s["direction"]), (level, 0, 555, 1))
        self.assertEqual(s["scenes"], 1)

    def test_back_tap_returns_to_play_and_consumes_the_tap(self):
        s = self.run_map(tap(BACK))
        self.assert_restored(s)
        self.assertEqual(s["used"], 2)  # no input left over for the game
        self.assertEqual(s["loads"], 0)
        # The game pointer goes back to where the compass was tapped.
        self.assertEqual((s["mouse_sets"], s["mouse_x"], s["mouse_y"]), (1, 120, 140))

    def test_back_waits_for_the_finger_to_lift(self):
        held = [(LDOWN,) + BACK, (0,) + MAP, (0,) + MAP]
        self.assertFalse(self.run_map(held)["closed"])
        self.assert_restored(self.run_map(held + [(LUP,) + BACK]))

    def test_floor_buttons_browse_visited_floors_then_back_restores(self):
        s = self.run_map(tap(DOWN) + tap(DOWN) + tap(UP) + tap(UP) + tap(UP), visited=0b1011)
        # 2 -> 4 (3 unvisited) -> stays (no deeper floor) -> 2 -> 1 -> stays.
        # The script then runs out; leaving the loop reloads the party's floor.
        self.assertFalse(s["closed"])
        self.assertEqual(s["drawn"], 1)
        self.assertEqual(s["loads"], 4)
        self.assertEqual(s["level"], 2)
        self.assertEqual(s["enabled"], DOWN_BIT | BACK_BIT)
        s = self.run_map(tap(DOWN) + tap(UP) + tap(UP) + tap(BACK), visited=0b1011)
        self.assert_restored(s)
        self.assertEqual(s["block"], 555)

    def test_disabled_floor_buttons_follow_visited_floors(self):
        self.assertEqual(self.run_map([], visited=0b10)["enabled"], BACK_BIT)
        self.assertEqual(self.run_map([], visited=0b11)["enabled"], UP_BIT | BACK_BIT)
        self.assertEqual(self.run_map([], visited=0b110)["enabled"], DOWN_BIT | BACK_BIT)

    def test_release_off_the_pressed_button_cancels(self):
        s = self.run_map(tap(BACK, release=MAP) + tap(MAP, release=BACK) + tap(UP, release=BACK))
        self.assertFalse(s["closed"])
        self.assertEqual(s["loads"], 0)
        self.assertEqual(self.run_map(tap(BACK, release=MAP) + tap(BACK))["used"], 4)

    def test_map_taps_do_nothing(self):
        s = self.run_map(tap(MAP) + tap((1270, 10)))
        self.assertFalse(s["closed"])
        self.assertEqual((s["loads"], s["draws"]), (0, 1))

    def test_keys_work_the_same_with_touch_on_and_off(self):
        for touch in (True, False):
            for exit_key in ("ESCAPE", "TAB"):
                s = self.run_map(key("UP") + key("DOWN") + key("DOWN") + key(exit_key), touch=touch)
                self.assert_restored(s)
                self.assertEqual(s["loads"], 4)  # 2->3, 3->2, 2->1, back to 2
                self.assertEqual(s["used"], 4)

    def test_touch_off_is_stock(self):
        s = self.run_map(tap(BACK) + tap(UP), touch=False)
        self.assertFalse(s["closed"])
        self.assertEqual((s["loads"], s["mouse_sets"], s["touch"]), (0, 0, 0))
        s = self.run_map(key("ESCAPE"), touch=False)
        self.assert_restored(s)
        self.assertEqual(s["mouse_sets"], 0)


if __name__ == "__main__":
    unittest.main()
