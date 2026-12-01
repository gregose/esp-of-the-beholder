# SPDX-License-Identifier: GPL-3.0-or-later
"""Optional EOB swipe pad that replaces the movement arrows (#33), run on the host.

PadHelperTests compiles eob_touch.h on its own and checks the pure stroke
classifier and the pad layout/rendering on a synthetic arrow panel with the
EOB1 geometry (faces, one-pixel bevels, a glyph per cell); no game art is used.

MovePadLoopTests extracts EoBCoreEngine's pad functions (interceptPointerEvent,
touch_updateMovePad, setup/draw/refresh, the live gate and setTouchMovePad)
verbatim from gui_eob.cpp and runs them in a stub engine: updateInput() polls
scripted events through interceptPointerEvent() as KyraEngine_v1::updateInput
does, and a stand-in for checkInput()/processButtonList() acts on any press
that still reaches the game (arrows and the 3D view act on press, a compass
stand-in on release). The pages are plain buffers, so the test also sees what
the pad shows on page 0 when each command runs. It does not run the real
button list, menus or backend touch path. The choice test (#84) runs the real
runDialogue loop with a stand-in for its DOS button hit test.

PreferencesRowTests checks the Preferences button table: the Movement row is
appended after Done, so the stock button indices are unchanged.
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
GUI = KYRA / "gui/gui_eob.cpp"
STATICRES = KYRA / "resource/staticres_eob.cpp"

(PENDING, TAP, FORWARD, BACK, TURN_LEFT, TURN_RIGHT, AMBIGUOUS, TIMEOUT) = range(8)

# Synthetic EOB1-like arrow panel: colours and face rectangles (x0, y0, x1, y1
# inclusive) in arrowArea order (forward, back, strafe left, strafe right,
# turn left, turn right).
PANEL = r"""
enum { FRAME = 1, LIGHT = 10, DARK = 11, FACE = 12 };
static const int faces[6][4] = {
	{ 25, 129, 42, 143 }, { 25, 146, 42, 160 }, { 6, 146, 22, 160 },
	{ 45, 146, 62, 160 }, { 6, 129, 22, 143 }, { 45, 129, 62, 143 }
};
static const int defs[6][4] = {
	{ 24, 128, 21, 16 }, { 24, 144, 21, 16 }, { 3, 144, 21, 16 },
	{ 45, 144, 21, 16 }, { 3, 128, 21, 16 }, { 45, 128, 21, 16 }
};
// Draws the panel into a 320x200 page; each cell gets glyph colour 20 + i.
static void drawPanel(unsigned char *page) {
	for (int y = 127; y <= 162; ++y)
		for (int x = 4; x <= 64; ++x)
			page[y * 320 + x] = FRAME;
	for (int i = 0; i < 6; ++i) {
		const int *f = faces[i];
		for (int y = f[1] - 1; y <= f[3] + 1; ++y)
			for (int x = f[0] - 1; x <= f[2] + 1; ++x) {
				unsigned char c = FACE;
				if (y == f[1] - 1 || x == f[2] + 1)
					c = LIGHT;
				if (x == f[0] - 1 || y == f[3] + 1)
					c = DARK;
				page[y * 320 + x] = c;
			}
		int cx = (f[0] + f[2]) / 2, cy = (f[1] + f[3]) / 2;
		for (int y = cy - 2; y <= cy + 2; ++y)
			for (int x = cx - 3; x <= cx + 3; ++x)
				page[y * 320 + x] = (unsigned char)(20 + i);
	}
}
"""

SHIM = r"""
#include <string.h>
#include "eob_touch.h"
using namespace Kyra::EoBTouch;
%(panel)s
extern "C" {
int classify(unsigned e, int m, int dx, int dy, bool rel) {
	return classifyPadStroke(e, m, dx, dy, rel, 20, 1000);
}
int direction(int dx, int dy, int minDistance) { return swipeDirection(dx, dy, minDistance); }
int arrow_def(int r) { return swipeArrowDef((SwipeResult)r); }
int glyph_for(int r) { return padGlyphForSwipe((SwipeResult)r); }
bool in_pad(int x, int y) {
	Area a;
	movePadArea(a);
	return areaContains(a, x, y);
}
static unsigned char page[320 * 200];
static unsigned char img[68 * 55];
static MovePad pad;
// mode 0: EOB1-like panel, 1: blank panel. out: ok, box, light, dark, face,
// glyph destinations (x, y) x4.
int layout(int mode, int *out) {
	memset(page, 0, sizeof(page));
	if (mode == 0)
		drawPanel(page);
	for (int y = 0; y < 55; ++y)
		memcpy(img + y * 68, page + (121 + y) * 320, 68);
	Area boxes[6];
	for (int i = 0; i < 6; ++i)
		boxes[i] = { defs[i][0] - 2, defs[i][1] - 2, defs[i][2] + 4, defs[i][3] + 4 };
	int ok = layoutMovePad(img, 68, 68, 55, 0, 121, boxes, pad);
	int n = 0;
	out[n++] = ok;
	out[n++] = pad.box.x; out[n++] = pad.box.y; out[n++] = pad.box.w; out[n++] = pad.box.h;
	out[n++] = pad.light; out[n++] = pad.dark; out[n++] = pad.face;
	for (int g = 0; g < kPadGlyphs; ++g) {
		out[n++] = pad.dstX[g];
		out[n++] = pad.dstY[g];
	}
	return ok;
}
// Renders the last layout; returns the pad pixels in out (w*h).
void render(int flash, unsigned char *out) {
	renderMovePad(out, img, 68, 0, 121, pad, flash);
}
}
"""

STUB = r"""
#include <cstdarg>
#include <list>
#include <string>
#include <string.h>
#include <vector>
#include "eob_touch.h"

typedef unsigned int uint32;
typedef unsigned char uint8;
template<class T> T MAX(T a, T b) { return a > b ? a : b; }

namespace Common {
enum { kPlatformSegaCD = 1 };
template<class T> using List = std::list<T>;
enum EventType { EVENT_INVALID = 0, EVENT_LBUTTONDOWN, EVENT_LBUTTONUP, EVENT_MOUSEMOVE, EVENT_KEYDOWN,
	EVENT_RBUTTONDOWN, EVENT_RBUTTONUP };
struct Point { int x = 0, y = 0; Point() {} Point(int px, int py) : x(px), y(py) {} };
struct Event { EventType type = EVENT_INVALID; Point mouse; };
struct EventManager {
	enum { LBUTTON = 1 };
	int buttons = 0;
	int getButtonState() const { return buttons; }
};
struct ConfigManager {
	static const char *const kApplicationDomain;
	std::string key, domain;
	bool value = false;
	int flushes = 0;
	void setBool(const char *k, bool v, const char *d) { key = k; value = v; domain = d; }
	void flushToDisk() { ++flushes; }
};
const char *const ConfigManager::kApplicationDomain = "scummvm";
}
static Common::ConfigManager confMan;
#define ConfMan confMan

namespace Kyra {
enum { kDebugLevelTouch = 1 };
template<class... A> void debugC(int, const char *, A...) {}

struct EoBCoreEngine;
struct Button;
struct Callback {
	EoBCoreEngine *vm;
	int def;
	int operator()(Button *);
};
struct Button { Button *nextButton; int index; Callback *buttonCallback; };
struct GUI_EoB { void *_touchKb = nullptr; };
struct OSystem { uint32 ms = 0; uint32 getMillis() { return ms; } };
struct EoBGuiButtonDef { int x, y, w, h; };
struct Screen {
	uint8 pages[3][320 * 200];
	int updates = 0;
	void copyRegionToBuffer(int page, int x, int y, int w, int h, uint8 *dest) {
		for (int i = 0; i < h; ++i)
			memcpy(dest + i * w, pages[page] + (y + i) * 320 + x, w);
	}
	void copyBlockToPage(int page, int x, int y, int w, int h, const uint8 *src) {
		for (int i = 0; i < h; ++i)
			memcpy(pages[page] + (y + i) * 320 + x, src + i * w, w);
	}
	void updateScreen() { ++updates; }
};

%(panel)s

// Arrow (defs 49-54) touch areas and a compass stand-in that acts on release.
static const int compass[4] = { 76, 128, 30, 30 };

struct EoBCoreEngine {
	struct Event {
		Common::Event event;
		Event() {}
		Event(Common::Event e) : event(e) {}
	};
	Common::List<Event> _eventList;
	OSystem sys;
	OSystem *_system = &sys;
	Common::EventManager events;
	Common::EventManager *_eventMan = &events;
	GUI_EoB gui;
	GUI_EoB *_gui = &gui;
	Screen screen;
	Screen *_screen = &screen;
	EoBGuiButtonDef _buttonDefs[60];
	int _transOffsY = 0, _updateFlags = 0, _exchangeCharacterId = -1;
	bool _configTouchControls = true, _prefMenuMovePad = true, _configTouchMovePad = false;
	int _configTouchSwipeDistance = 20, _configTouchSwipeMaxMs = 1000, _configTouchPadFlashMs = 250;
	enum { kTouchPadArtW = 68, kTouchPadArtH = 55 };
	EoBTouch::MovePad _touchPad;
	bool _touchPadReady = false;
	uint8 _touchPadArt[kTouchPadArtW * kTouchPadArtH];
	uint8 _touchPadBuf[kTouchPadArtW * kTouchPadArtH];
	bool _touchPadStroke = false, _touchPadStrokeMain = false, _isSaveAllowed = false;
	bool _choosingDialogueButton = false;
	int _touchPadX = 0, _touchPadY = 0, _touchPadMaxMove = 0;
	uint32 _touchPadStart = 0;
	EoBTouch::SwipeResult _touchPadCommand = EoBTouch::kSwipePending;
	bool _touchPadFlashing = false;
	uint32 _touchPadFlashUntil = 0;

	Button buttons[6];
	Callback callbacks[6];
	Button *_activeButtons = nullptr;
	std::vector<int> moves;     // arrow defs, in order
	std::vector<int> flashes;   // pad state on page 0 when each move ran
	std::vector<int> states;    // distinct pad states seen on page 0 after each frame
	int taps = 0, arrowPresses = 0, compassReleases = 0, leaked = 0;
	// Script: (kind, x, y, ms). kind 1 down, 2 up, 3 move, 4 key, 5 release
	// polled away by another loop, 6 right down, 7 right up, 0 nothing.
	// ms < 0: delivered in the same poll as the previous entry.
	// nested: the next frame's events are polled inside a move (an animation).
	const int *script = nullptr;
	int count = 0, next = 0;
	bool pollAllowed = false;
	int nestedAt = -1, deferredAt = -1;
	// prompt: events from promptFrom to promptTo are polled by a nested
	// non-main loop (textPageBreak's checkInput(0, false)) with the arrows active.
	int promptFrom = -1, promptTo = -1;
	uint8 refs[6][68 * 55];  // stock, idle, flash 0-3

	EoBCoreEngine() {
		memset(_buttonDefs, 0, sizeof(_buttonDefs));
		for (int i = 0; i < 6; ++i)
			_buttonDefs[49 + i] = { defs[i][0], defs[i][1], defs[i][2], defs[i][3] };
	}
	void setArrows(bool on) {
		_activeButtons = nullptr;
		if (!on)
			return;
		for (int i = 5; i >= 0; --i) {
			callbacks[i] = { this, 49 + i };
			buttons[i] = { _activeButtons, 49 + i + 1, &callbacks[i] };
			_activeButtons = &buttons[i];
		}
	}
	// gui_drawPlayField: PLAYFLD to page 2, pad setup, then page 2 to page 0.
	void drawPlayField(bool art) {
		memset(screen.pages, 0, sizeof(screen.pages));
		if (art)
			drawPanel(screen.pages[2]);
		touch_setupMovePad();
		memcpy(screen.pages[0], screen.pages[2], sizeof(screen.pages[0]));
	}
	void makeRefs() {
		if (!_touchPadReady)
			return;
		const EoBTouch::Rect &b = _touchPad.box;
		for (int y = 0; y < b.h; ++y)
			memcpy(refs[0] + y * b.w, _touchPadArt + (b.y - 121 + y) * 68 + b.x, b.w);
		for (int f = -1; f < 4; ++f)
			EoBTouch::renderMovePad(refs[f + 2], _touchPadArt, 68, 0, 121, _touchPad, f);
	}
	// -2 stock arrows, -1 idle pad, 0-3 flash, 9 anything else
	int padState(int page) {
		if (!_touchPadReady)
			return -2;
		const EoBTouch::Rect &b = _touchPad.box;
		uint8 cur[68 * 55];
		screen.copyRegionToBuffer(page, b.x, b.y, b.w, b.h, cur);
		for (int r = 0; r < 6; ++r)
			if (!memcmp(cur, refs[r], b.w * b.h))
				return r - 2;
		return 9;
	}
	int move(int def) {
		moves.push_back(def);
		flashes.push_back(padState(0));
		if (nestedAt >= 0 && next == nestedAt) {
			pollAllowed = true;
			updateInput();
		}
		if (deferredAt >= 0 && next == deferredAt)
			pollAllowed = true;
		return 0;
	}
	void updateInput() {
		beforeInputPoll();
		bool first = true;
		while (pollAllowed && next < count) {
			const int *f = script + next * 4;
			if (!first && f[3] >= 0)
				break;
			first = false;
			++next;
			Common::Event e;
			e.mouse = Common::Point(f[1], f[2]);
			switch (f[0]) {
			case 1: e.type = Common::EVENT_LBUTTONDOWN; events.buttons = 1; break;
			case 2: e.type = Common::EVENT_LBUTTONUP; events.buttons = 0; break;
			case 3: e.type = Common::EVENT_MOUSEMOVE; break;
			case 4: e.type = Common::EVENT_KEYDOWN; break;
			case 5: events.buttons = 0; continue;
			case 6: e.type = Common::EVENT_RBUTTONDOWN; break;
			case 7: e.type = Common::EVENT_RBUTTONUP; break;
			default: continue;
			}
			if (interceptPointerEvent(e))
				continue;
			if (e.type != Common::EVENT_MOUSEMOVE)
				_eventList.push_back(Event(e));
		}
		pollAllowed = false;
	}
	static bool in(const int *r, int x, int y) {
		return x >= r[0] && x <= r[0] + r[2] && y >= r[1] && y <= r[1] + r[3];
	}
	// textPageBreak: polls checkInput(0, false) until a click outside the pad.
	void pageBreak() {
		while (next < promptTo) {
			sys.ms += script[next * 4 + 3] < 0 ? 0 : script[next * 4 + 3];
			pollAllowed = true;
			updateInput();
			_eventList.clear();
		}
	}
	// Stand-in for checkInput(_activeButtons, true) + processButtonList().
	void checkInput() {
		_isSaveAllowed = true;
		updateInput();
		_isSaveAllowed = false;
		if (_eventList.empty())
			return;
		const Common::Event &e = _eventList.front().event;
		int x = e.mouse.x, y = e.mouse.y;
		EoBTouch::Area pad;
		EoBTouch::movePadArea(pad);
		if ((e.type == Common::EVENT_LBUTTONDOWN || e.type == Common::EVENT_LBUTTONUP ||
		     e.type == Common::EVENT_RBUTTONDOWN || e.type == Common::EVENT_RBUTTONUP) && EoBTouch::areaContains(pad, x, y))
			++leaked;
		if (e.type == Common::EVENT_LBUTTONDOWN) {
			for (int i = 0; i < 6 && _activeButtons; ++i) {
				EoBTouch::Area a;
				EoBTouch::arrowArea(49 + i, a);
				if (EoBTouch::areaContains(a, x, y)) {
					++arrowPresses;
					move(49 + i);
					return;
				}
			}
			if (x < 176 && y < 120)
				++taps;
		} else if (e.type == Common::EVENT_LBUTTONUP && in(compass, x, y)) {
			++compassReleases;
		}
	}
	void runFrame() {
		if (next == promptFrom)
			pageBreak();
		if (next < count)
			sys.ms += script[next * 4 + 3] < 0 ? 0 : script[next * 4 + 3];
		pollAllowed = true;
		if (_configTouchControls)
			touch_updateMovePad();
		checkInput();
		if (!_eventList.empty())
			_eventList.pop_front();
		int s = padState(0);
		if (states.empty() || states.back() != s)
			states.push_back(s);
	}

	void setTouchMovePad(bool enabled);
	Button *touch_findActiveButton(int def);
	bool touch_movePadShown() const;
	bool touch_movePadOwnsArea();
	bool touch_movePadLive();
	void touch_setupMovePad();
	void touch_drawMovePad(int page, int flash);
	void touch_refreshMovePad();
	void beforeInputPoll();
	bool interceptPointerEvent(const Common::Event &event);
	void touch_updateMovePad();

	struct { int platform = 0; } _flags;
	struct Text { void printDialogueText(int, int) {} } text;
	Text *txt() { return &text; }
	void gui_drawDialogueBox() {}
	int numChoices = 0;
	void setupDialogueButtons(int, int count, va_list &) { numChoices = count; }
	bool shouldQuit() const { return next >= count && _eventList.empty(); }
	int runDialogue(int dialogueTextId, int numStr, int loopButtonId, ...);
	int processDialogue() {
		pollAllowed = true;
		updateInput();
		if (_eventList.empty())
			return 0;
		Common::Event e = _eventList.front().event;
		_eventList.pop_front();
		// DOS two- and three-choice layouts at a row overlapping the arrow panel.
		const int positions[] = {59, 166, 4, 112, 220};
		const int *left = positions + (numChoices == 2 ? 0 : 2);
		for (int i = 0; i < numChoices; ++i) {
			if (e.type == Common::EVENT_LBUTTONDOWN && e.mouse.x >= left[i] && e.mouse.x <= left[i] + 95 &&
			    e.mouse.y >= 144 && e.mouse.y <= 153)
				return i + 1;
		}
		return 0;
	}
};

int Callback::operator()(Button *) { return vm->move(def); }

%(code)s
}

extern "C" int dialogue_choice(int numChoices, int x, int *postDialogueMove) {
	using namespace Kyra;
	EoBCoreEngine vm;
	vm._configTouchMovePad = true;
	vm.setArrows(true);
	vm.drawPlayField(true);
	vm.makeRefs();
	const int tap[] = {1, x, 148, 8, 2, x, 148, -1};
	vm.script = tap;
	vm.count = 2;
	int choice = vm.runDialogue(-1, numChoices, -1, "a", "b", "c");
	// Return to the dungeon without resetting the input state.
	const int swipe[] = {1, 34, 148, 8, 2, 34, 125, -1};
	vm.script = swipe;
	vm.next = 0;
	vm.runFrame();
	*postDialogueMove = vm.moves.size() == 1 ? vm.moves.front() : -1;
	return choice;
}

// out: moves n, moves..., flashes..., states n, states..., taps, arrow presses,
// compass releases, leaked, queued, stroke open, ready
extern "C" void run(const int *script, int count, int padMode, int arrows, int exchange, int keyboard,
                    int updateFlags, int art, int nestedAt, int deferredAt, int promptFrom, int promptTo, int *out) {
	using namespace Kyra;
	EoBCoreEngine vm;
	vm._configTouchMovePad = padMode != 0;
	vm.setArrows(arrows != 0);
	vm._exchangeCharacterId = exchange;
	vm.gui._touchKb = keyboard ? &vm : nullptr;
	vm._updateFlags = updateFlags;
	vm.drawPlayField(art != 0);
	vm.makeRefs();
	vm.script = script;
	vm.count = count;
	vm.nestedAt = nestedAt;
	vm.deferredAt = deferredAt;
	vm.promptFrom = promptFrom;
	vm.promptTo = promptTo;
	vm.states.push_back(vm.padState(0));
	for (int guard = 0; vm.next < count && guard < 10000; ++guard)
		vm.runFrame();
	for (int i = 0; i < 40; ++i) {  // let any flash run out
		vm.sys.ms += 8;
		vm.runFrame();
	}
	int n = 0;
	out[n++] = (int)vm.moves.size();
	for (int m : vm.moves)
		out[n++] = m;
	for (int f : vm.flashes)
		out[n++] = f;
	out[n++] = (int)vm.states.size();
	for (int s : vm.states)
		out[n++] = s;
	out[n++] = vm.taps;
	out[n++] = vm.arrowPresses;
	out[n++] = vm.compassReleases;
	out[n++] = vm.leaked;
	out[n++] = (int)vm._eventList.size();
	out[n++] = vm._touchPadStroke;
	out[n++] = vm._touchPadReady;
}

// A completed main-loop swipe can be waiting when a prompt begins.
extern "C" int pending_at_prompt() {
	using namespace Kyra;
	EoBCoreEngine vm;
	vm._configTouchMovePad = true;
	vm.setArrows(true);
	vm.drawPlayField(true);
	vm.makeRefs();
	const int script[] = {1, 34, 148, 8, 3, 34, 125, -1, 2, 34, 125, -1};
	vm.script = script;
	vm.count = 3;
	vm._isSaveAllowed = true;
	vm.pollAllowed = true;
	vm.updateInput();
	vm._isSaveAllowed = false;
	if (vm._touchPadCommand == EoBTouch::kSwipePending)
		return -1;
	// A nested poll can be empty, as with a waiting text prompt.
	vm.updateInput();
	vm.touch_updateMovePad();
	return (int)vm.moves.size();
}

// Preferences switching: toggles through setTouchMovePad + touch_refreshMovePad
// (the clickedCamp path). out: per step page 0 state, page 2 state; then the
// stored key, value, domain-is-application, flushes.
extern "C" void toggle(int *out, char *key) {
	using namespace Kyra;
	EoBCoreEngine vm;
	vm.setArrows(true);
	vm.drawPlayField(true);
	vm.makeRefs();
	int n = 0;
	out[n++] = vm.padState(0);
	out[n++] = vm.padState(2);
	vm.setTouchMovePad(true);
	vm.touch_refreshMovePad();
	out[n++] = vm.padState(0);
	out[n++] = vm.padState(2);
	out[n++] = confMan.value;
	vm.setTouchMovePad(false);
	vm.touch_refreshMovePad();
	out[n++] = vm.padState(0);
	out[n++] = vm.padState(2);
	out[n++] = confMan.value;
	out[n++] = confMan.domain == Common::ConfigManager::kApplicationDomain;
	out[n++] = confMan.flushes;
	strcpy(key, confMan.key.c_str());
	// A reload in Pad mode (load game / new level): the pad is drawn on page 2
	// before it is copied to page 0.
	vm._configTouchMovePad = true;
	vm.drawPlayField(true);
	out[n++] = vm.padState(0);
	out[n++] = vm.padState(2);
}
"""

DOWN, UP, MOVE, KEY, EATEN, RDOWN, RUP = 1, 2, 3, 4, 5, 6, 7
SAME = -1
FRAME_MS = 8
STOCK, IDLE, NONE = -2, -1, 9
G_FWD, G_BACK, G_LEFT, G_RIGHT = range(4)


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


def build(tmp, name, source):
    path = Path(tmp) / f"{name}.cpp"
    path.write_text(source)
    library = Path(tmp) / f"{name}.so"
    subprocess.run([shutil.which("c++") or "c++", "-std=c++11", "-Wall", "-Werror", "-shared", "-fPIC",
                    "-I", str(KYRA / "engine"), str(path), "-o", str(library)], check=True)
    return ctypes.CDLL(str(library))


def stroke(start, end, steps=3, step_ms=FRAME_MS):
    """A press at start, steady moves to end over `steps` frames, then a release."""
    (x0, y0), (x1, y1) = start, end
    frames = [(DOWN, x0, y0, FRAME_MS)]
    for i in range(1, steps + 1):
        frames.append((MOVE, x0 + (x1 - x0) * i // steps, y0 + (y1 - y0) * i // steps, step_ms))
    frames.append((UP, x1, y1, step_ms))
    return frames


def flick(start, end):
    """Press, move and release all polled before the main loop sees any of it."""
    return [(DOWN, *start, FRAME_MS), (MOVE, *end, SAME), (UP, *end, SAME)]


def idle(n=3):
    return [(0, 0, 0, FRAME_MS)] * n


CENTRE = (34, 148)


class PadHelperTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.lib = build(cls.temp.name, "helpers", SHIM % {"panel": PANEL})

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def test_four_directions_map_to_step_and_turn_arrows(self):
        cases = {(0, -30): (FORWARD, 49, G_FWD), (0, 30): (BACK, 50, G_BACK),
                 (-30, 0): (TURN_LEFT, 53, G_LEFT), (30, 0): (TURN_RIGHT, 54, G_RIGHT)}
        for (dx, dy), (result, arrow, glyph) in cases.items():
            r = self.lib.direction(dx, dy, 20)
            self.assertEqual(r, result, (dx, dy))
            self.assertEqual(self.lib.arrow_def(r), arrow)
            self.assertEqual(self.lib.glyph_for(r), glyph)

    def test_no_swipe_strafes_and_no_glyph_for_rejected_strokes(self):
        self.assertEqual({self.lib.arrow_def(r) for r in range(8)}, {-1, 49, 50, 53, 54})
        for r in (PENDING, TAP, AMBIGUOUS, TIMEOUT):
            self.assertEqual(self.lib.glyph_for(r), -1)

    def test_decided_only_at_release(self):
        self.assertEqual(self.lib.classify(5000, 30, 0, -30, False), PENDING)
        self.assertEqual(self.lib.classify(100, 30, 0, -30, True), FORWARD)

    def test_short_moves_and_taps_do_nothing(self):
        for move, dx, dy in ((0, 0, 0), (8, 8, 0), (19, 0, -19)):
            self.assertEqual(self.lib.classify(100, move, dx, dy, True), TAP)
        # A long still hold does nothing either.
        self.assertEqual(self.lib.classify(5000, 2, 1, 1, True), TAP)

    def test_threshold_diagonal_out_and_back_and_timeout(self):
        self.assertEqual(self.lib.classify(100, 20, 0, -20, True), FORWARD)
        self.assertEqual(self.lib.classify(100, 25, 0, 0, True), AMBIGUOUS)
        self.assertEqual(self.lib.classify(100, 30, 30, 21, True), AMBIGUOUS)
        self.assertEqual(self.lib.classify(100, 30, 30, 20, True), TURN_RIGHT)  # exactly 1.5:1
        self.assertEqual(self.lib.classify(1000, 30, 0, -30, True), FORWARD)
        self.assertEqual(self.lib.classify(1001, 30, 0, -30, True), TIMEOUT)

    def test_pad_area_is_the_arrow_envelope(self):
        for x, y, inside in ((0, 121, True), (67, 175, True), (68, 140, False), (30, 120, False),
                             (30, 176, False), (90, 140, False)):
            self.assertEqual(bool(self.lib.in_pad(x, y)), inside, (x, y))

    def layout(self, mode=0):
        out = (ctypes.c_int * 32)()
        ok = self.lib.layout(mode, out)
        return ok, list(out)

    def test_layout_from_the_stock_arrow_panel(self):
        ok, out = self.layout()
        self.assertTrue(ok)
        self.assertEqual(out[1:5], [5, 128, 59, 34])   # x 5-63, y 128-161
        self.assertEqual(out[5:8], [10, 11, 12])       # stock light, dark and face colours
        # Forward and back stay; the turn glyphs move to the middle of the sides.
        self.assertEqual(out[8:16], [25, 129, 25, 146, 6, 138, 45, 138])

    def test_unrecognised_panel_keeps_the_arrows(self):
        ok, _ = self.layout(mode=1)
        self.assertFalse(ok)

    def rendered(self, flash):
        _, out = self.layout()
        w, h = out[3], out[4]
        buf = (ctypes.c_ubyte * (w * h))()
        self.lib.render(flash, buf)
        return w, h, list(buf)

    def test_idle_pad_is_a_raised_panel_with_four_glyphs_and_no_strafe(self):
        w, h, px = self.rendered(-1)
        self.assertEqual(px[1], 10)                  # top edge light
        self.assertEqual(px[w + w - 1], 10)          # right edge light
        self.assertEqual(px[(h - 1) * w + 5], 11)    # bottom edge dark
        self.assertEqual(px[w], 11)                  # left edge dark
        colours = set(px)
        self.assertEqual(colours & {20, 21, 24, 25}, {20, 21, 24, 25})  # forward, back, turn glyphs
        self.assertFalse(colours & {22, 23})                            # no strafe glyphs
        self.assertNotIn(1, colours)                                    # no frame/separator lines

    def test_flash_is_pressed_with_only_the_accepted_glyph(self):
        for flash, colour in ((G_FWD, 20), (G_BACK, 21), (G_LEFT, 24), (G_RIGHT, 25)):
            w, h, px = self.rendered(flash)
            self.assertEqual(px[1], 11, flash)          # pressed: top edge dark
            self.assertEqual(px[(h - 1) * w + 5], 10)   # bottom edge light
            glyphs = set(px) & {20, 21, 22, 23, 24, 25}
            self.assertEqual(glyphs, {colour}, flash)


class MovePadLoopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = GUI.read_text()
        code = "\n\n".join(extract(source, sig) for sig in (
            "void EoBCoreEngine::setTouchMovePad(bool enabled) {",
            "Button *EoBCoreEngine::touch_findActiveButton(int def) {",
            "bool EoBCoreEngine::touch_movePadShown() const {",
            "bool EoBCoreEngine::touch_movePadOwnsArea() {",
            "bool EoBCoreEngine::touch_movePadLive() {",
            "void EoBCoreEngine::touch_setupMovePad() {",
            "void EoBCoreEngine::touch_drawMovePad(int page, int flash) {",
            "void EoBCoreEngine::touch_refreshMovePad() {",
            "void EoBCoreEngine::beforeInputPoll() {",
            "bool EoBCoreEngine::interceptPointerEvent(const Common::Event &event) {",
            "void EoBCoreEngine::touch_updateMovePad() {",
        ))
        code += "\n\n" + extract((KYRA / "engine/eobcommon.cpp").read_text(),
                                 "int EoBCoreEngine::runDialogue(")
        cls.temp = tempfile.TemporaryDirectory()
        cls.lib = build(cls.temp.name, "loop", STUB % {"code": code, "panel": PANEL})

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def run_loop(self, frames, pad=True, arrows=True, exchange=-1, keyboard=False, update_flags=0, art=True,
                 nested_at=-1, deferred_at=-1, prompt=(-1, -1)):
        flat = (ctypes.c_int * (4 * len(frames) + 1))(*[v for f in frames for v in f])
        out = (ctypes.c_int * 512)()
        self.lib.run(flat, len(frames), int(pad), int(arrows), exchange, int(keyboard), update_flags, int(art),
                     nested_at, deferred_at, prompt[0], prompt[1], out)
        n = out[0]
        moves = list(out[1:1 + n])
        flashes = list(out[1 + n:1 + 2 * n])
        i = 1 + 2 * n
        s = out[i]
        states = list(out[i + 1:i + 1 + s])
        rest = list(out[i + 1 + s:i + 8 + s])
        keys = ("taps", "arrow_presses", "compass", "leaked", "queued", "open", "ready")
        return {"moves": moves, "flashes": flashes, "states": states, **dict(zip(keys, rest))}

    def assert_clean(self, r):
        self.assertEqual((r["taps"], r["arrow_presses"], r["compass"], r["leaked"], r["queued"], r["open"]),
                         (0, 0, 0, 0, 0, 0))

    def test_each_direction_sends_one_command_with_its_flash(self):
        cases = (((34, 125), 49, G_FWD), ((34, 172), 50, G_BACK), ((5, 148), 53, G_LEFT), ((64, 148), 54, G_RIGHT))
        for end, arrow, glyph in cases:
            r = self.run_loop(stroke(CENTRE, end) + idle())
            self.assertEqual(r["moves"], [arrow], end)
            self.assertEqual(r["flashes"], [glyph], end)   # shown before the move runs
            self.assertEqual(r["states"], [IDLE, glyph, IDLE], end)
            self.assert_clean(r)

    def test_stroke_crossing_and_ending_on_other_controls_leaks_nothing(self):
        # Ends over the compass (acts on release), the view and the message row.
        for end in ((90, 148), (34, 60), (34, 190)):
            r = self.run_loop(stroke((34, 165), end, steps=5) + idle())
            self.assertEqual(len(r["moves"]), 1, end)
            self.assert_clean(r)
        r = self.run_loop(stroke(CENTRE, (90, 148)) + idle())
        self.assertEqual(r["moves"], [54])
        self.assert_clean(r)

    def test_taps_jitter_holds_diagonals_and_timeouts_do_nothing_and_do_not_flash(self):
        scripts = (
            stroke(CENTRE, CENTRE, steps=1),                          # tap, also on a hidden arrow
            stroke((10, 130), (14, 126)),                             # jitter on turn left's old area
            [(DOWN, *CENTRE, FRAME_MS)] + [(MOVE, 35, 149, 100)] * 10 + [(UP, 35, 149, FRAME_MS)],  # long hold
            stroke(CENTRE, (60, 125)),                                # diagonal
            [(DOWN, *CENTRE, FRAME_MS), (MOVE, 34, 125, FRAME_MS), (UP, 34, 146, FRAME_MS)],  # out and back
            stroke(CENTRE, (34, 125), steps=10, step_ms=120),         # too slow
        )
        for frames in scripts:
            r = self.run_loop(frames + idle())
            self.assertEqual((r["moves"], r["states"]), ([], [IDLE]), frames[:2])
            self.assert_clean(r)

    def test_quick_flick_polled_in_one_go_dispatches_once(self):
        r = self.run_loop(flick(CENTRE, (34, 125)) + idle())
        self.assertEqual(r["moves"], [49])
        self.assert_clean(r)

    def test_flick_during_a_move_animation_is_dropped_not_replayed(self):
        # The second flick is polled inside the first move's own loop: no backlog.
        first = stroke(CENTRE, (64, 148))
        r = self.run_loop(first + flick(CENTRE, (34, 125)) + idle(), nested_at=len(first))
        self.assertEqual((r["moves"], r["flashes"]), ([54], [G_RIGHT]))
        self.assertEqual(r["states"], [IDLE, G_RIGHT, IDLE])
        self.assert_clean(r)
        # Several flicks inside one move, and a press there lifted after it.
        for tail in (flick(CENTRE, (34, 125)) + [(DOWN, *CENTRE, SAME), (MOVE, 34, 172, SAME), (UP, 34, 172, SAME)],
                     [(DOWN, *CENTRE, FRAME_MS)] + [(MOVE, 34, 125, FRAME_MS), (UP, 34, 125, FRAME_MS)]):
            r = self.run_loop(first + tail + idle(), nested_at=len(first))
            self.assertEqual(r["moves"], [54])
            self.assert_clean(r)
        # A fresh swipe afterwards still works at once.
        r = self.run_loop(first + flick(CENTRE, (34, 125)) + idle(1) + stroke(CENTRE, (5, 148)) + idle(),
                          nested_at=len(first))
        self.assertEqual(r["moves"], [54, 53])
        self.assert_clean(r)

    def test_unpolled_flick_during_move_is_drained_without_backlog(self):
        first = stroke(CENTRE, (64, 148))
        delayed = flick(CENTRE, (34, 125))
        fresh = stroke(CENTRE, (5, 148))
        r = self.run_loop(first + delayed + idle(1) + fresh + idle(), deferred_at=len(first))
        self.assertEqual((r["moves"], r["flashes"]), ([54, 53], [G_RIGHT, G_LEFT]))
        self.assert_clean(r)
        held = [(DOWN, *CENTRE, FRAME_MS), (MOVE, 34, 125, FRAME_MS), (UP, 34, 125, FRAME_MS)]
        r = self.run_loop(first + held + fresh + idle(), deferred_at=len(first))
        self.assertEqual(r["moves"], [54, 53])
        self.assert_clean(r)
        # Draining the pad must not eat unrelated real input.
        r = self.run_loop(first + delayed + [(DOWN, 110, 50, SAME)] + idle(),
                          deferred_at=len(first))
        self.assertEqual((r["moves"], r["taps"], r["leaked"]), ([54], 1, 0))

    def test_strokes_during_a_text_prompt_are_dropped(self):
        # textPageBreak polls checkInput(0, false) while the arrow list is active.
        for during in (stroke(CENTRE, (34, 125)), flick(CENTRE, (5, 148)),
                       [(DOWN, *CENTRE, FRAME_MS), (MOVE, 34, 125, FRAME_MS)]):  # lifted after the prompt
            lead = idle(2)
            frames = lead + during + [(UP, 34, 125, FRAME_MS)] * (during[-1][0] != UP) + idle()
            r = self.run_loop(frames, prompt=(len(lead), len(lead) + len(during)))
            self.assertEqual((r["moves"], r["states"]), ([], [IDLE]), during[:2])
            self.assert_clean(r)
        lead = idle(2)
        r = self.run_loop(lead + stroke(CENTRE, (34, 125)) + stroke(CENTRE, (34, 172)) + idle(),
                          prompt=(len(lead), len(lead) + 5))
        self.assertEqual(r["moves"], [50])
        self.assert_clean(r)

    def test_pending_or_in_progress_swipe_is_cancelled_by_empty_prompt_poll(self):
        self.assertEqual(self.lib.pending_at_prompt(), 0)
        frames = [(DOWN, *CENTRE, FRAME_MS)] + idle(1) + [
            (MOVE, 34, 125, FRAME_MS), (UP, 34, 125, FRAME_MS),
        ] + idle()
        r = self.run_loop(frames, prompt=(1, 2))
        self.assertEqual((r["moves"], r["states"]), ([], [IDLE]))
        self.assert_clean(r)

    def test_blocked_step_still_flashes(self):
        # The stub never moves the party; the command and its flash still happen.
        r = self.run_loop(stroke(CENTRE, (34, 125)) + idle())
        self.assertEqual((r["moves"], r["flashes"]), ([49], [G_FWD]))

    def test_repeated_commands_each_flash(self):
        r = self.run_loop(stroke(CENTRE, (34, 125)) + stroke(CENTRE, (34, 125)) + idle(40))
        self.assertEqual((r["moves"], r["flashes"]), ([49, 49], [G_FWD, G_FWD]))
        self.assertEqual(r["states"][0], IDLE)
        self.assertEqual(r["states"][-1], IDLE)

    def test_release_polled_away_drops_the_stroke(self):
        frames = [(DOWN, *CENTRE, FRAME_MS), (MOVE, 34, 125, FRAME_MS), (EATEN, 34, 125, FRAME_MS)] + idle()
        r = self.run_loop(frames)
        self.assertEqual(r["moves"], [])
        self.assert_clean(r)
        # The next stroke works.
        r = self.run_loop(frames + stroke(CENTRE, (5, 148)) + idle())
        self.assertEqual(r["moves"], [53])

    def test_new_press_after_a_lost_release_starts_over(self):
        frames = [(DOWN, *CENTRE, FRAME_MS), (MOVE, 34, 125, FRAME_MS)] + stroke(CENTRE, (34, 172)) + idle()
        r = self.run_loop(frames)
        self.assertEqual(r["moves"], [50])
        self.assert_clean(r)

    def test_right_button_on_the_pad_is_not_a_hidden_arrow(self):
        r = self.run_loop([(RDOWN, 10, 150, FRAME_MS), (RUP, 10, 150, FRAME_MS)] + idle())
        self.assertEqual(r["moves"], [])
        self.assert_clean(r)

    def test_view_taps_and_keys_are_untouched(self):
        r = self.run_loop(stroke((100, 60), (100, 60), steps=1) + [(KEY, 0, 0, FRAME_MS)] + idle())
        self.assertEqual((r["taps"], r["moves"], r["leaked"]), (1, [], 0))
        # A swipe started on the view is a stock press there, never a pad command.
        r = self.run_loop(stroke((100, 100), (30, 150)) + idle())
        self.assertEqual((r["taps"], r["moves"]), (1, []))

    def test_spellbook_keeps_the_pad_like_the_arrows(self):
        r = self.run_loop(stroke(CENTRE, (34, 125)) + idle(), update_flags=1)
        self.assertEqual(r["moves"], [49])

    def test_dialogue_choices_receive_taps_with_dungeon_arrows_still_active(self):
        # Tap the part of each left button that overlaps the pad, then the others.
        for positions in ((64, 213), (51, 159, 267)):
            for choice, x in enumerate(positions, start=1):
                with self.subTest(count=len(positions), choice=choice):
                    move = ctypes.c_int()
                    self.assertEqual(self.lib.dialogue_choice(len(positions), x, ctypes.byref(move)), choice)
                    self.assertEqual(move.value, 49)  # first dungeon swipe moves forward once

    def test_modal_swap_and_keyboard_gate_the_pad(self):
        # Another button list (camp menu, automap): its own buttons
        # get the touch; the pad neither strokes nor flashes.
        r = self.run_loop(stroke(CENTRE, (34, 125)) + idle(), arrows=False)
        self.assertEqual((r["moves"], r["states"], r["open"]), ([], [IDLE], 0))
        # Place swap: no command, and the hidden arrows never see the touch.
        r = self.run_loop(stroke(CENTRE, (34, 125)) + idle(), exchange=2)
        self.assertEqual((r["moves"], r["states"], r["leaked"], r["open"]), ([], [IDLE], 0, 0))
        # Touch keyboard up: the keyboard's input path keeps the touches.
        r = self.run_loop(stroke(CENTRE, (34, 125)) + idle(), keyboard=True)
        self.assertEqual((r["states"], r["open"]), ([IDLE], 0))
        self.assertNotIn(G_FWD, r["flashes"])

    def test_arrows_mode_is_stock(self):
        r = self.run_loop(stroke((30, 135), (30, 60)) + idle(), pad=False)
        self.assertEqual((r["moves"], r["arrow_presses"], r["states"]), ([49], 1, [STOCK]))
        r = self.run_loop(stroke((10, 160), (10, 160), steps=1) + idle(), pad=False)
        self.assertEqual(r["moves"], [51])   # strafe stays in Arrows mode

    def test_unrecognised_art_keeps_the_arrows_in_pad_mode(self):
        r = self.run_loop(stroke((30, 135), (30, 60)) + idle(), art=False)
        self.assertEqual((r["ready"], r["moves"], r["arrow_presses"]), (0, [49], 1))

    def test_switching_both_ways_redraws_and_persists(self):
        out = (ctypes.c_int * 16)()
        key = ctypes.create_string_buffer(64)
        self.lib.toggle(out, key)
        self.assertEqual(list(out[:2]), [STOCK, STOCK])     # default: Arrows
        self.assertEqual(list(out[2:5]), [IDLE, IDLE, 1])   # Swipe pad, both pages, saved
        self.assertEqual(list(out[5:8]), [STOCK, STOCK, 0]) # Arrows again
        self.assertEqual(list(out[8:10]), [1, 2])           # application domain, flushed each time
        self.assertEqual(key.value, b"eob_touch_move_pad")
        self.assertEqual(list(out[10:12]), [IDLE, IDLE])    # play field reload in Pad mode


class PreferencesRowTests(unittest.TestCase):
    def test_movement_row_after_done_keeps_stock_indices(self):
        source = STATICRES.read_text()
        table = source[source.index("buttonDefsDefault[] = {"):]
        table = table[:table.index("};")]
        rows = [tuple(int(v) for v in m.groups()) for m in
                re.finditer(r"\{\s*(-?\d+),\s*(-?\d+),\s*(-?\d+),\s*(-?\d+),\s*(-?\d+),\s*(-?\d+),\s*(-?\d+)\s*\}", table)]
        init = source[source.index("void EoBCoreEngine::initMenus()"):]
        self.assertIn("firstButtonStrId = _prefMenuDeviceVolume ? 56 : 62;", init)
        self.assertIn("_prefMenuPlatformOffset = _prefMenuDeviceVolume ? 44 : 50;", init)
        self.assertIn("_menuDefs[2].numButtons++;", init)
        for first, offset, count, labels in ((56, 44, 5, [18, 20, 19, 73, 8, 74]), (62, 50, 4, [18, 19, 73, 8, 74])):
            used = rows[first:first + count + 1]
            self.assertEqual([r[0] for r in used], labels)
            indices = [0x8000 | (first + i + 1 - offset) for i in range(count + 1)]
            # Stock rows keep 0x800D.. ; Done stays where runCampMenu expects it.
            self.assertEqual(indices[0], 0x800D)
            self.assertEqual(indices[-2], 0x8011 if count == 5 else 0x8010)
            movement = indices[-1]
            self.assertEqual(movement, 0x8012 if count == 5 else 0x8011)
            self.assertLess(used[-1][2] + used[-1][4], used[-2][2])   # above Done
            self.assertEqual(used[-1][2], used[-3][2] + 17)           # next row below Autosave
        gui = GUI.read_text()
        self.assertIn("inputFlag > 0x8000 && inputFlag < 0x8013", gui)
        self.assertIn('"Movement: %s", _vm->_configTouchMovePad ? "Swipe pad" : "Arrows"', gui)


if __name__ == "__main__":
    unittest.main()
