# SPDX-License-Identifier: GPL-3.0-or-later
"""Swipe navigation on the EOB 3D view (#33), run on the host.

SwipeClassifierTests compiles eob_touch.h on its own and checks the pure
decision helpers. SceneSwipeLoopTests extracts EoBCoreEngine's
touch_sceneSwipeAllowed, touch_updateSceneSwipe and touch_findActiveButton
verbatim from gui_eob.cpp and runs them in a stub main loop: each frame the
hook runs first, then a stand-in for checkInput()/processButtonList() handles
the head event like the stock buttons do (a left press on the view is a
scene click, a press on an arrow moves), then removeInputTop(). The script
drives the queued events, pointer and held-button state, so the real hook
decides what each stroke does. The stub does not draw, run the real button
list or run the backend touch path.
"""

import ctypes
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KYRA = ROOT / "third_party/scummvm/engines/kyra"
GUI = KYRA / "gui/gui_eob.cpp"

(PENDING, TAP, FORWARD, BACK, TURN_LEFT, TURN_RIGHT, AMBIGUOUS, TIMEOUT) = range(8)

SHIM = r"""
#include "eob_touch.h"
using namespace Kyra::EoBTouch;
extern "C" {
int classify(unsigned e, int m, int dx, int dy, bool rel) {
	return classifySwipe(e, m, dx, dy, rel, 450, 8, 20, 1000);
}
int classify_min(int m, int dy, int minDistance) {
	return classifySwipe(100, m, 0, dy, true, 450, 8, minDistance, 1000);
}
int direction(int dx, int dy, int minDistance) { return swipeDirection(dx, dy, minDistance); }
int arrow_def(int r) { return swipeArrowDef((SwipeResult)r); }
bool in_view(int x, int y) {
	Area a;
	sceneViewport(0, a);
	return areaContains(a, x, y);
}
}
"""

STUB = r"""
#include <list>
#include <vector>
#include "eob_touch.h"

typedef unsigned int uint32;
template<class T> T MAX(T a, T b) { return a > b ? a : b; }

namespace Common {
template<class T> using List = std::list<T>;
enum Platform { kPlatformDOS, kPlatformSegaCD };
enum EventType { EVENT_INVALID = 0, EVENT_LBUTTONDOWN = 1, EVENT_LBUTTONUP = 2, EVENT_KEYDOWN = 3, EVENT_RBUTTONDOWN = 4 };
struct Point { int x = 0, y = 0; Point() {} Point(int px, int py) : x(px), y(py) {} };
struct Event { EventType type = EVENT_INVALID; Point mouse; };
struct EventManager {
	enum { LBUTTON = 1 };
	int buttons = 0;
	Point pos;
	int getButtonState() const { return buttons; }
};
}

namespace Kyra {
enum { kDebugLevelTouch = 1 };
static int touchLogs = 0;
template<class... A> void debugC(int, const char *, A...) { ++touchLogs; }

struct EoBCoreEngine;
struct Button;
struct Callback {
	EoBCoreEngine *vm;
	int def;
	int operator()(Button *);
};
struct Button { Button *nextButton; int index; Callback *buttonCallback; };
struct GUI_EoB { void *_touchKb = nullptr; };
struct Flags { Common::Platform platform = Common::kPlatformDOS; bool useHiRes = false; };
struct OSystem { uint32 ms = 0; uint32 getMillis() { return ms; } };

// Stock movement arrow rectangles (button defs 49-54) for the stand-in
// button list.
static const int arrowRects[6][4] = {
	{ 24, 128, 21, 16 }, { 24, 144, 21, 16 }, { 3, 144, 21, 16 },
	{ 45, 144, 21, 16 }, { 3, 128, 21, 16 }, { 45, 128, 21, 16 }
};

struct EoBCoreEngine {
	struct Event {
		Common::Event event;
		bool causedSkip = false;
		Event() {}
		Event(Common::Event e) : event(e) {}
	};
	Common::List<Event> _eventList;
	Flags _flags;
	OSystem sys;
	OSystem *_system = &sys;
	Common::EventManager events;
	Common::EventManager *_eventMan = &events;
	GUI_EoB gui;
	GUI_EoB *_gui = &gui;
	int _transOffsY = 0, _sceneXoffset = 0;
	int _updateFlags = 0, _exchangeCharacterId = -1;
	bool _configTouchControls = true;
	int _configTouchLongPressMs = 450, _configTouchMoveTolerance = 8;
	int _configTouchSwipeDistance = 20, _configTouchSwipeMaxMs = 1000;
	bool _touchSwipeActive = false, _touchSwipeTimedOut = false;
	Event _touchSwipeDown;
	int _touchSwipeX = 0, _touchSwipeY = 0, _touchSwipeMaxMove = 0;
	uint32 _touchSwipeStart = 0;

	Button buttons[6];
	Callback callbacks[6];
	Button *_activeButtons = nullptr;
	bool blocked = false;
	int block = 100;
	int _itemInHand = 0;
	std::vector<int> moves;   // arrow defs, in order
	std::vector<int> taps;    // x, y of each scene click
	int arrowPresses = 0;
	// Script: per frame (kind, x, y, ms). kind 1 down, 2 up, 3 move, 4 key,
	// 0 nothing. ms advances the clock before the frame.
	const int *script = nullptr;
	int frames = 0, frame = 0;
	bool delivered = false;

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
	int move(int def) {
		moves.push_back(def);
		if (!blocked && def != 53 && def != 54)
			block += def == 49 ? 1 : -1;
		return 0;
	}
	void updateInput() {
		if (delivered || frame >= frames)
			return;
		delivered = true;
		const int *f = script + frame * 4;
		Common::Event e;
		e.mouse = Common::Point(f[1], f[2]);
		switch (f[0]) {
		case 1: e.type = Common::EVENT_LBUTTONDOWN; events.buttons = 1; break;
		case 2: e.type = Common::EVENT_LBUTTONUP; events.buttons = 0; break;
		case 4: e.type = Common::EVENT_KEYDOWN; break;
		case 5: e.type = Common::EVENT_LBUTTONUP; events.buttons = 0; events.pos = e.mouse; return; // release eaten elsewhere
		default: break;
		}
		if (f[0] == 1 || f[0] == 2 || f[0] == 3)
			events.pos = e.mouse;
		if (e.type != Common::EVENT_INVALID)
			_eventList.push_back(Event(e));
	}
	Common::Point getMousePos() { return events.pos; }
	// Stand-in for checkInput() + processButtonList(): the head mouse event
	// acts on press, as every EOB play-field button does.
	void checkInput() {
		updateInput();
		while (!_eventList.empty()) {
			const Common::Event &e = _eventList.front().event;
			if (e.type == Common::EVENT_LBUTTONDOWN) {
				int x = e.mouse.x, y = e.mouse.y;
				for (int i = 0; i < 6 && _activeButtons; ++i) {
					const int *r = arrowRects[i];
					if (x >= r[0] && x <= r[0] + r[2] && y >= r[1] && y <= r[1] + r[3]) {
						++arrowPresses;
						move(49 + i);
						return;
					}
				}
				if (x < 176 && y >= 8 && y <= 120) {
					taps.push_back(x);
					taps.push_back(y);
					_itemInHand = 0;  // thrown or dropped, as the stock scene buttons do
				}
				return;
			}
			if (e.type == Common::EVENT_LBUTTONUP || e.type == Common::EVENT_KEYDOWN)
				return;
			_eventList.pop_front();
		}
	}
	void removeInputTop() {
		if (!_eventList.empty())
			_eventList.pop_front();
	}
	void runFrame() {
		sys.ms += script[frame * 4 + 3];
		delivered = false;
		if (_configTouchControls)
			touch_updateSceneSwipe();
		checkInput();
		removeInputTop();
		++frame;
	}

	Button *touch_findActiveButton(int def);
	bool touch_sceneSwipeAllowed();
	void touch_updateSceneSwipe();
};

int Callback::operator()(Button *) { return vm->move(def); }

%(code)s
}

// out: number of moves, moves..., number of taps, taps..., queued events,
// stroke still active, arrow presses, item in hand
extern "C" void run(const int *script, int frames, int touch, int arrows, int updateFlags, int exchange,
                    int keyboard, int blocked, int hand, int *out) {
	using namespace Kyra;
	EoBCoreEngine vm;
	vm._configTouchControls = touch != 0;
	vm.setArrows(arrows != 0);
	vm._updateFlags = updateFlags;
	vm._exchangeCharacterId = exchange;
	vm.gui._touchKb = keyboard ? &vm : nullptr;
	vm.blocked = blocked != 0;
	vm._itemInHand = hand;
	vm.script = script;
	vm.frames = frames;
	while (vm.frame < frames)
		vm.runFrame();
	int n = 0;
	out[n++] = (int)vm.moves.size();
	for (int m : vm.moves)
		out[n++] = m;
	out[n++] = (int)vm.taps.size() / 2;
	for (int t : vm.taps)
		out[n++] = t;
	out[n++] = (int)vm._eventList.size();
	out[n++] = vm._touchSwipeActive;
	out[n++] = vm.arrowPresses;
	out[n++] = vm._itemInHand;
}
"""

DOWN, UP, MOVE, KEY, EATEN = 1, 2, 3, 4, 5
FRAME_MS = 8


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


def build(tmp, name, source, *extra):
    path = Path(tmp) / f"{name}.cpp"
    path.write_text(source)
    library = Path(tmp) / f"{name}.so"
    subprocess.run([shutil.which("c++") or "c++", "-std=c++11", "-Wall", "-Werror", "-shared", "-fPIC",
                    "-I", str(KYRA / "engine"), *extra, str(path), "-o", str(library)], check=True)
    return ctypes.CDLL(str(library))


def stroke(start, end, steps=4, step_ms=FRAME_MS):
    """A press at start, steady moves to end over `steps` frames, then a release."""
    (x0, y0), (x1, y1) = start, end
    frames = [(DOWN, x0, y0, FRAME_MS)]
    for i in range(1, steps + 1):
        frames.append((MOVE, x0 + (x1 - x0) * i // steps, y0 + (y1 - y0) * i // steps, step_ms))
    frames.append((UP, x1, y1, step_ms))
    return frames


def idle(n=3):
    return [(0, 0, 0, FRAME_MS)] * n


class SwipeClassifierTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.lib = build(cls.temp.name, "classify", SHIM)

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def test_four_directions_map_to_step_and_turn_arrows(self):
        cases = {(0, -30): (FORWARD, 49), (0, 30): (BACK, 50),
                 (-30, 0): (TURN_LEFT, 53), (30, 0): (TURN_RIGHT, 54)}
        for (dx, dy), (result, arrow) in cases.items():
            r = self.lib.direction(dx, dy, 20)
            self.assertEqual(r, result, (dx, dy))
            self.assertEqual(self.lib.arrow_def(r), arrow)

    def test_no_swipe_strafes(self):
        arrows = {self.lib.arrow_def(r) for r in range(8)}
        self.assertEqual(arrows, {-1, 49, 50, 53, 54})  # never 51/52 (strafe)

    def test_jitter_within_tolerance_is_a_tap(self):
        for move in (0, 1, 8):
            self.assertEqual(self.lib.classify(100, move, move, -move, True), TAP)
        self.assertEqual(self.lib.classify(100, 8, 0, 0, False), PENDING)

    def test_held_still_becomes_the_v1_press(self):
        self.assertEqual(self.lib.classify(449, 3, 3, 0, False), PENDING)
        self.assertEqual(self.lib.classify(450, 3, 3, 0, False), TAP)

    def test_jitter_below_the_swipe_distance_is_a_tap_on_release(self):
        for move, dx, dy in ((9, 9, 0), (12, -5, 12), (19, 0, -19), (19, 3, 0)):
            self.assertEqual(self.lib.classify(100, move, dx, dy, True), TAP, (move, dx, dy))
        # Past the tolerance it waits for the release, however long it is held.
        self.assertEqual(self.lib.classify(450, 9, 9, 0, False), PENDING)
        self.assertEqual(self.lib.classify(5000, 19, 0, 19, False), PENDING)
        self.assertEqual(self.lib.classify(5000, 19, 0, 19, True), TAP)

    def test_distance_threshold(self):
        self.assertEqual(self.lib.classify(100, 19, 0, -19, True), TAP)
        self.assertEqual(self.lib.classify(100, 20, 0, -20, True), FORWARD)
        # Reached the swipe distance, then came back or ended short: nothing.
        self.assertEqual(self.lib.classify(100, 20, 0, 0, True), AMBIGUOUS)
        self.assertEqual(self.lib.classify(100, 25, 0, -19, True), AMBIGUOUS)
        self.assertEqual(self.lib.classify(1001, 20, 0, -20, False), TIMEOUT)

    def test_diagonals_are_ambiguous(self):
        self.assertEqual(self.lib.direction(30, 20, 20), TURN_RIGHT)  # exactly 1.5:1
        self.assertEqual(self.lib.direction(30, 21, 20), AMBIGUOUS)
        self.assertEqual(self.lib.direction(-25, -25, 20), AMBIGUOUS)
        self.assertEqual(self.lib.direction(-14, -21, 20), FORWARD)

    def test_slow_stroke_times_out(self):
        self.assertEqual(self.lib.classify(1000, 30, 0, -30, True), FORWARD)
        self.assertEqual(self.lib.classify(1001, 30, 0, -30, True), TIMEOUT)

    def test_min_distance_never_below_tolerance(self):
        self.assertEqual(self.lib.classify_min(8, -8, 5), TAP)
        self.assertEqual(self.lib.classify_min(9, -9, 5), FORWARD)

    def test_viewport_is_the_176x120_scene(self):
        for x, y, inside in ((0, 0, True), (175, 119, True), (176, 60, False), (60, 120, False),
                             (30, 135, False), (250, 30, False)):
            self.assertEqual(bool(self.lib.in_view(x, y)), inside, (x, y))


class SceneSwipeLoopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = GUI.read_text()
        code = "\n\n".join(extract(source, sig) for sig in (
            "Button *EoBCoreEngine::touch_findActiveButton(int def) {",
            "bool EoBCoreEngine::touch_sceneSwipeAllowed() {",
            "void EoBCoreEngine::touch_updateSceneSwipe() {",
        ))
        cls.temp = tempfile.TemporaryDirectory()
        cls.lib = build(cls.temp.name, "loop", STUB % {"code": code})

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def run_loop(self, frames, touch=True, arrows=True, update_flags=0, exchange=-1, keyboard=False,
                 blocked=False, hand=0):
        flat = (ctypes.c_int * (4 * len(frames) + 1))(*[v for f in frames for v in f])
        out = (ctypes.c_int * 256)()
        self.lib.run(flat, len(frames), int(touch), int(arrows), update_flags, exchange, int(keyboard),
                     int(blocked), hand, out)
        n = out[0]
        moves = list(out[1:1 + n])
        t = out[1 + n]
        taps = [tuple(out[2 + n + 2 * i:4 + n + 2 * i]) for i in range(t)]
        rest = out[2 + n + 2 * t:6 + n + 2 * t]
        return {"moves": moves, "taps": taps, "queued": rest[0], "active": rest[1], "arrow_presses": rest[2],
                "hand": rest[3]}

    def assert_only_moves(self, r, moves):
        self.assertEqual(r["moves"], moves)
        self.assertEqual(r["taps"], [])
        self.assertEqual((r["queued"], r["active"]), (0, 0))

    def test_each_direction_sends_one_movement_command(self):
        centre = (88, 60)
        for end, arrow in (((88, 20), 49), ((88, 100), 50), ((40, 60), 53), ((136, 60), 54)):
            self.assert_only_moves(self.run_loop(stroke(centre, end) + idle()), [arrow])

    def test_jittery_tap_still_clicks_the_scene(self):
        r = self.run_loop(stroke((60, 110), (65, 106)) + idle())
        self.assertEqual(r["moves"], [])
        self.assertEqual(r["taps"], [(60, 110)])
        self.assertEqual((r["queued"], r["active"]), (0, 0))

    def test_jitter_short_of_the_swipe_distance_still_clicks_the_scene(self):
        # Door/wall area, floor item area, and the throw area with an item in hand.
        for start, end in (((88, 50), (100, 42)), ((40, 110), (40, 96)), ((60, 30), (72, 30))):
            r = self.run_loop(stroke(start, end) + idle(), hand=7)
            self.assertEqual((r["moves"], r["taps"], r["hand"]), ([], [start], 0), start)
            self.assertEqual((r["queued"], r["active"]), (0, 0))

    def test_swipe_with_an_item_in_hand_keeps_it(self):
        r = self.run_loop(stroke((60, 30), (60, 100)) + idle(), hand=7)
        self.assert_only_moves(r, [50])
        self.assertEqual(r["hand"], 7)

    def test_quick_tap_released_on_the_next_frame(self):
        frames = [(DOWN, 100, 50, FRAME_MS), (UP, 100, 50, 0)]
        r = self.run_loop(frames + idle())
        self.assertEqual(r["taps"], [(100, 50)])

    def test_long_press_acts_as_the_v1_press_while_held(self):
        frames = [(DOWN, 120, 40, FRAME_MS)] + [(MOVE, 121, 41, 50)] * 9
        r = self.run_loop(frames)
        self.assertEqual(r["taps"], [(120, 40)])
        self.assertEqual(r["active"], 0)
        r = self.run_loop(frames + [(UP, 121, 41, FRAME_MS)] + idle())
        self.assertEqual((r["taps"], r["moves"], r["queued"]), ([(120, 40)], [], 0))

    def test_swipe_starting_on_a_scene_target_crossing_others_sends_no_click(self):
        # Starts on the floor-item area, crosses the centre wall area.
        self.assert_only_moves(self.run_loop(stroke((88, 112), (88, 30), steps=6) + idle()), [49])

    def test_swipe_ending_outside_the_view_still_moves_once(self):
        self.assert_only_moves(self.run_loop(stroke((100, 100), (100, 190)) + idle()), [50])
        self.assert_only_moves(self.run_loop(stroke((150, 60), (300, 60)) + idle()), [54])
        # Ending over the arrows does not press them.
        r = self.run_loop(stroke((30, 100), (30, 135)) + idle())
        self.assert_only_moves(r, [50])
        self.assertEqual(r["arrow_presses"], 0)

    def test_touch_starting_outside_the_view_never_swipes(self):
        for start, end in (((250, 30), (190, 30)), ((100, 185), (100, 120)), ((176, 60), (120, 60))):
            r = self.run_loop(stroke(start, end) + idle())
            self.assertEqual((r["moves"], r["taps"], r["queued"], r["active"]), ([], [], 0, 0), start)
        # A drag starting on the forward arrow still presses it once, as stock.
        r = self.run_loop(stroke((30, 135), (30, 40)) + idle())
        self.assertEqual((r["moves"], r["arrow_presses"], r["taps"]), ([49], 1, []))

    def test_diagonal_and_out_and_back_strokes_do_nothing(self):
        for end in ((118, 30), (60, 88), (110, 38)):
            r = self.run_loop(stroke((88, 60), end) + idle())
            self.assert_only_moves(r, [])
        # Out to the swipe distance and back again is neither a tap nor a swipe.
        frames = [(DOWN, 88, 60, FRAME_MS), (MOVE, 110, 60, FRAME_MS), (UP, 90, 60, FRAME_MS)]
        self.assert_only_moves(self.run_loop(frames + idle()), [])

    def test_blocked_move_consumes_the_swipe(self):
        r = self.run_loop(stroke((88, 60), (88, 10)) + idle(), blocked=True)
        self.assert_only_moves(r, [49])

    def test_no_repeat_or_backlog_from_one_long_stroke(self):
        r = self.run_loop(stroke((88, 115), (88, 0), steps=20) + idle(10))
        self.assert_only_moves(r, [49])
        r = self.run_loop(stroke((88, 60), (88, 20)) + stroke((88, 60), (88, 20)) + idle())
        self.assert_only_moves(r, [49, 49])

    def test_slow_stroke_times_out_without_tap_or_move(self):
        r = self.run_loop(stroke((88, 100), (88, 20), steps=10, step_ms=120) + idle())
        self.assert_only_moves(r, [])

    def test_modal_swap_spellbook_and_keyboard_gate_swipes(self):
        swipe = stroke((88, 60), (88, 20)) + idle()
        for kwargs in ({"arrows": False}, {"update_flags": 1}, {"exchange": 2}, {"keyboard": True}):
            r = self.run_loop(swipe, **kwargs)
            self.assertEqual(r["moves"], [], kwargs)
            # Left to the stock buttons: the press is a scene click, as before.
            self.assertEqual(r["taps"], [(88, 60)], kwargs)

    def test_touch_mode_off_is_stock(self):
        r = self.run_loop(stroke((88, 60), (88, 20)) + idle(), touch=False)
        self.assertEqual((r["moves"], r["taps"]), ([], [(88, 60)]))

    def test_keys_during_a_stroke_still_reach_the_game(self):
        frames = [(DOWN, 88, 60, FRAME_MS), (KEY, 88, 40, FRAME_MS), (UP, 88, 20, FRAME_MS)] + idle()
        self.assert_only_moves(self.run_loop(frames), [49])

    def test_release_taken_by_another_loop_drops_the_stroke(self):
        frames = [(DOWN, 88, 60, FRAME_MS), (MOVE, 88, 30, FRAME_MS), (EATEN, 88, 20, FRAME_MS)] + idle()
        self.assert_only_moves(self.run_loop(frames), [])
        # The next tap is handled normally.
        r = self.run_loop(frames + stroke((50, 50), (50, 50), steps=1) + idle())
        self.assertEqual((r["moves"], r["taps"]), ([], [(50, 50)]))


if __name__ == "__main__":
    unittest.main()
