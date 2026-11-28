// Downstream addition (ESP of the Beholder, issues #9, #59): touch keyboard core,
// text-entry signal and the EOB hook arbitration against a model of the
// stock GUI_EoB::getTextInput loop.

#include <cxxtest/TestSuite.h>

#include "common/events.h"
#include "common/text_entry.h"
#include "common/touch_keyboard.h"
#include "engines/kyra/gui/eob_touch_keyboard_input.h"
#include "engines/kyra/gui/eob_touch_keyboard_layout.h"

namespace TouchKeyboardTest {

using namespace Common::TouchKeyboard;
namespace EoBKb = Kyra::EoBTouchKeyboard;

enum {
	kQ = 0, kW = 1, kE = 2, kA = 10, kS = 11, kPage = 19, kZ = 20, kX = 21, kM = 26,
	kDel = 27, kCancel = 28, kHide = 29, kSpace = 30, kDone = 31
};

enum { kCollapsedCancel = 0, kCollapsedKeyboard = 1 };

// Around the EOB1 manual-check field (getTextInput(answ, 10, 103, 15, ...)),
// as the renderer computes it. It overlaps keyboard rows on purpose.
inline Common::Rect manualCheckReopenArea() {
	return Common::Rect(64, 95, 216, 120);
}

inline Common::Point centre(const Core &core, int key) {
	const KeyDef &k = core.currentPage().keys[key];
	return Common::Point(k.x + k.w / 2, k.y + k.h / 2);
}

inline Common::Point fieldPoint(int col) {
	return Common::Point(EoBKb::kFieldTextX + col * 8 + 1, 72);
}

inline void tap(Core &core, const Common::Point &p, uint32 &now) {
	core.pointerDown(p, now);
	now += 50;
	core.pointerUp(p, now);
	now += 50;
}

inline void tapKey(Core &core, int key, uint32 &now) {
	tap(core, centre(core, key), now);
}

inline Common::KeyState key(Common::KeyCode code, uint16 ascii) {
	Common::KeyState k;
	k.keycode = code;
	k.ascii = ascii;
	return k;
}

// Model the keyboard-active DOS path of GUI_EoB::getTextInput. Each outer
// iteration refreshes the cursor mirror and resets _keyPressed; the inner
// loop calls the hook, consumes a front KEYDOWN and removes the front event.
// The editing rules below mirror the stock code.
class StockLoopModel {
public:
	StockLoopModel(Core &core, const char *text, int maxLen) : _core(core), _maxLen(maxLen), _numEvents(0), _done(false), _cancelled(false) {
		memset(_dest, 0, sizeof(_dest));
		Common::strlcpy(_dest, text, maxLen + 1);
		_len = strlen(_dest);
		_pos = _len >= _maxLen ? _len - 1 : _len;
		_keyPressed.reset();
	}

	void pushKey(const Common::KeyState &k) {
		assert(_numEvents < ARRAYSIZE(_events));
		_events[_numEvents].type = Common::EVENT_KEYDOWN;
		_events[_numEvents++].kbd = k;
	}

	void pushMouse() {
		assert(_numEvents < ARRAYSIZE(_events));
		_events[_numEvents++].type = Common::EVENT_LBUTTONUP;
	}

	// Runs one outer iteration. Returns false if the inner loop found no input.
	bool outerIteration() {
		_core.setCursor(_pos, _len, _maxLen);
		int in = 0;
		_keyPressed.reset();

		for (int pass = 0; !in && pass < 8; ++pass) {
			const bool keyDown = _numEvents && _events[0].type == Common::EVENT_KEYDOWN;
			bool editKeyDown = false;
			for (uint i = 0; i < _numEvents; ++i) {
				if (_events[i].type == Common::EVENT_KEYDOWN && EoBKb::isEditingInput(_events[i].kbd))
					editKeyDown = true;
			}
			in = EoBKb::arbitrateTouchInput(_core, keyDown, editKeyDown, _keyPressed);
			if (_numEvents) {
				EoBKb::consumeFrontKeyDown(_events[0], _keyPressed, in);
				for (uint i = 1; i < _numEvents; ++i)
					_events[i - 1] = _events[i];
				--_numEvents;
			}
		}
		if (!in)
			return false;

		if (_keyPressed.keycode == Common::KEYCODE_BACKSPACE) {
			if (_pos > 0 && _pos < _len) {
				for (int i = _pos; i < _len; i++)
					_dest[i - 1] = _dest[i];
			}
			if (_pos > 0) {
				_dest[--_len] = 0;
				_pos--;
			}
		} else if (_keyPressed.keycode == Common::KEYCODE_LEFT) {
			if (_pos > 0)
				_pos--;
		} else if (_keyPressed.keycode == Common::KEYCODE_RIGHT) {
			if (_pos < _len && _pos < (_maxLen - 1))
				_pos++;
		} else if (in > 31 && in < 126) {
			if (!(in == 32 && _pos == 0)) {
				if (_pos < _len) {
					for (int i = _maxLen - 2; i >= _pos; i--)
						_dest[i + 1] = _dest[i];
					_dest[_pos++] = in;
					if (_len == _maxLen)
						_dest[_len] = 0;
				} else {
					if (_pos == _maxLen) {
						_pos--;
						_len--;
					}
					_dest[_pos++] = in;
					_dest[_pos] = 0;
				}
				if (++_len > _maxLen)
					_len = _maxLen;
				if (_pos > (_maxLen - 1))
					_pos = _maxLen - 1;
			}
		}

		_done = _keyPressed.keycode == Common::KEYCODE_RETURN;
		_cancelled = _keyPressed.keycode == Common::KEYCODE_ESCAPE;
		return true;
	}

	int run() {
		int iterations = 0;
		while (!_done && !_cancelled && iterations < 200 && outerIteration())
			++iterations;
		return iterations;
	}

	Core &_core;
	char _dest[32];
	int _len, _pos, _maxLen;
	Common::Event _events[16];
	uint _numEvents;
	Common::KeyState _keyPressed;
	bool _done, _cancelled;
};

struct SignalLog {
	int begins, ends;
	Common::Rect lastRect;
	bool lastEngineKeyboard;
};

inline void signalCallback(bool active, const Common::TextEntryInfo *info, void *userData) {
	SignalLog *log = (SignalLog *)userData;
	if (active) {
		++log->begins;
		log->lastRect = info->keyboardRect;
		log->lastEngineKeyboard = info->engineKeyboard;
	} else {
		++log->ends;
	}
}

} // End of namespace TouchKeyboardTest

class TouchKeyboardTestSuite : public CxxTest::TestSuite {
public:
	typedef Common::Point P;

	void setUp() {
		_now = 1000;
		_core.begin(&Kyra::EoBTouchKeyboard::kLayout, _now);
		_core.setCursor(0, 0, 10);
	}

	Common::TouchKeyboard::Action pop() {
		Common::TouchKeyboard::Action a;
		a.type = Common::TouchKeyboard::kActNone;
		a.ch = 0;
		_core.popAction(a);
		return a;
	}

	void test_hit_inside_keys_and_regions() {
		using namespace TouchKeyboardTest;
		TS_ASSERT_EQUALS(_core.hitTest(centre(_core, kQ)), (int)kQ);
		TS_ASSERT_EQUALS(_core.hitTest(centre(_core, kDone)), (int)kDone);
		TS_ASSERT_EQUALS(_core.hitTest(P(20, 59)), (int)Core::kHitNone);   // above the panel
		TS_ASSERT_EQUALS(_core.hitTest(P(20, 60)), (int)Core::kHitField);  // panel margin above the field
		TS_ASSERT_EQUALS(_core.hitTest(P(20, 81)), (int)Core::kHitField);
		TS_ASSERT_EQUALS(_core.hitTest(P(20, 82)), (int)kQ);               // first band starts at field.bottom
		TS_ASSERT_EQUALS(_core.hitTest(P(320, 100)), (int)Core::kHitNone); // right of the panel
	}

	void test_hit_gaps_row_ends_and_bands() {
		using namespace TouchKeyboardTest;
		// Horizontal gap between Q [6,35) and W [37,66): nearest key wins.
		TS_ASSERT_EQUALS(_core.hitTest(P(35, 99)), (int)kQ);
		TS_ASSERT_EQUALS(_core.hitTest(P(36, 99)), (int)kW);
		// Row ends reach the panel edges.
		TS_ASSERT_EQUALS(_core.hitTest(P(0, 99)), (int)kQ);
		TS_ASSERT_EQUALS(_core.hitTest(P(0, 127)), (int)kA);
		TS_ASSERT_EQUALS(_core.hitTest(P(319, 199)), (int)kDone);
		// Band boundary between rows 86-111 and 114-139 sits at y 113.
		TS_ASSERT_EQUALS(_core.hitTest(P(20, 112)), (int)kQ);
		TS_ASSERT_EQUALS(_core.hitTest(P(20, 113)), (int)kA);
		// Last band ends at the panel bottom.
		TS_ASSERT_EQUALS(_core.hitTest(P(150, 199)), (int)kSpace);
	}

	void test_hit_full_pitch_cells_without_dead_pixels() {
		using namespace TouchKeyboardTest;
		int counts[Core::kMaxKeys] = {};
		int dead = 0;
		for (int y = 82; y < 200; ++y) {
			for (int x = 0; x < 320; ++x) {
				const int hit = _core.hitTest(P(x, y));
				if (hit < 0)
					++dead;
				else
					++counts[hit];
			}
		}
		TS_ASSERT_EQUALS(dead, 0);
		TS_ASSERT_EQUALS(counts[kW], 31 * 31);  // top row: 31 px tall
		TS_ASSERT_EQUALS(counts[kS], 31 * 28);
		TS_ASSERT_EQUALS(counts[kX], 31 * 28);
	}

	void test_disabled_key_cell_is_inert() {
		using namespace TouchKeyboardTest;
		_core.takePageDirty();
		_core.setKeyEnabled(0, kCancel, false);
		int dirty;
		TS_ASSERT(_core.takeKeyDirty(dirty));
		TS_ASSERT_EQUALS(dirty, (int)kCancel);
		TS_ASSERT(!_core.isKeyEnabled(0, kCancel));
		TS_ASSERT_EQUALS(_core.hitTest(P(30, 180)), (int)Core::kHitNone);
		TS_ASSERT_EQUALS(_core.hitTest(P(66, 180)), (int)Core::kHitNone); // still CANCEL's cell
		TS_ASSERT_EQUALS(_core.hitTest(P(67, 180)), (int)kHide);
		tap(_core, P(30, 180), _now);
		TS_ASSERT(!_core.hasAction());
	}

	void test_commit_on_release_and_slides() {
		using namespace TouchKeyboardTest;
		_core.takePageDirty();
		int dirty;

		_core.pointerDown(centre(_core, kQ), _now);
		TS_ASSERT_EQUALS(_core.pressedKey(), (int)kQ);
		TS_ASSERT(!_core.hasAction());
		TS_ASSERT(_core.takeKeyDirty(dirty));
		TS_ASSERT_EQUALS(dirty, (int)kQ);
		TS_ASSERT(!_core.takeKeyDirty(dirty));

		_core.pointerMove(centre(_core, kW), _now + 10);
		TS_ASSERT_EQUALS(_core.pressedKey(), (int)kW);
		TS_ASSERT(_core.takeKeyDirty(dirty));
		TS_ASSERT_EQUALS(dirty, (int)kQ);
		TS_ASSERT(_core.takeKeyDirty(dirty));
		TS_ASSERT_EQUALS(dirty, (int)kW);

		_core.pointerUp(centre(_core, kW), _now + 20);
		TS_ASSERT_EQUALS(_core.pressedKey(), -1);
		Common::TouchKeyboard::Action a = pop();
		TS_ASSERT_EQUALS(a.type, Common::TouchKeyboard::kActChar);
		TS_ASSERT_EQUALS(a.ch, 'W');

		// Slide out of the panel: nothing commits.
		_core.pointerDown(centre(_core, kE), _now + 30);
		_core.pointerMove(P(100, 20), _now + 40);
		TS_ASSERT_EQUALS(_core.pressedKey(), -1);
		_core.pointerUp(P(100, 20), _now + 50);
		TS_ASSERT(!_core.hasAction());

		// Down outside the panel is ignored, and so is its up inside.
		_core.pointerDown(P(100, 20), _now + 60);
		TS_ASSERT(!_core.isCaptured());
		_core.pointerUp(centre(_core, kQ), _now + 70);
		TS_ASSERT(!_core.hasAction());
	}

	void test_special_keys() {
		using namespace TouchKeyboardTest;
		tapKey(_core, kSpace, _now);
		tapKey(_core, kDone, _now);
		tapKey(_core, kCancel, _now);
		Common::TouchKeyboard::Action a = pop();
		TS_ASSERT_EQUALS(a.type, Common::TouchKeyboard::kActChar);
		TS_ASSERT_EQUALS(a.ch, ' ');
		TS_ASSERT_EQUALS(pop().type, Common::TouchKeyboard::kActDone);
		TS_ASSERT_EQUALS(pop().type, Common::TouchKeyboard::kActCancel);
	}

	void test_delete_repeat_timing() {
		using namespace TouchKeyboardTest;
		const P del = centre(_core, kDel);

		// Released before the delay: fires once, on release.
		_core.pointerDown(del, 1000);
		_core.update(1399);
		TS_ASSERT(!_core.hasAction());
		_core.pointerUp(del, 1399);
		TS_ASSERT_EQUALS(pop().type, Common::TouchKeyboard::kActBackspace);
		TS_ASSERT(!_core.hasAction());

		// Held: fires at the delay, then every interval; release adds nothing.
		_core.pointerDown(del, 2000);
		_core.update(2399);
		TS_ASSERT(!_core.hasAction());
		_core.update(2400);
		TS_ASSERT_EQUALS(pop().type, Common::TouchKeyboard::kActBackspace);
		_core.update(2499);
		TS_ASSERT(!_core.hasAction());
		_core.update(2500);
		TS_ASSERT_EQUALS(pop().type, Common::TouchKeyboard::kActBackspace);
		_core.update(2600);
		TS_ASSERT_EQUALS(pop().type, Common::TouchKeyboard::kActBackspace);
		_core.pointerUp(del, 2650);
		TS_ASSERT(!_core.hasAction());

		// Sliding off stops the repeat; the release commits the key underneath.
		_core.pointerDown(del, 3000);
		_core.pointerMove(centre(_core, kM), 3300);
		_core.update(3500);
		TS_ASSERT(!_core.hasAction());
		_core.pointerUp(centre(_core, kM), 3600);
		Common::TouchKeyboard::Action a = pop();
		TS_ASSERT_EQUALS(a.type, Common::TouchKeyboard::kActChar);
		TS_ASSERT_EQUALS(a.ch, 'M');
	}

	void test_paging() {
		using namespace TouchKeyboardTest;
		TS_ASSERT(_core.takePageDirty());  // begin requests a full draw
		TS_ASSERT(!_core.takePageDirty());

		tapKey(_core, kPage, _now);
		TS_ASSERT_EQUALS(_core.page(), (uint8)Kyra::EoBTouchKeyboard::kPageSymbols);
		TS_ASSERT(_core.takePageDirty());
		TS_ASSERT(!_core.hasAction());
		int dirty;
		TS_ASSERT(!_core.takeKeyDirty(dirty));

		tapKey(_core, kQ, _now);
		Common::TouchKeyboard::Action a = pop();
		TS_ASSERT_EQUALS(a.ch, '1');

		tapKey(_core, kPage, _now);  // ABC
		TS_ASSERT_EQUALS(_core.page(), (uint8)Kyra::EoBTouchKeyboard::kPageLetters);
		TS_ASSERT(_core.takePageDirty());
	}

	void test_field_tap_arithmetic_and_clamps() {
		using namespace TouchKeyboardTest;
		_core.setCursor(5, 5, 10);
		TS_ASSERT_EQUALS(_core.fieldTapTarget(0), 0);
		TS_ASSERT_EQUALS(_core.fieldTapTarget(Kyra::EoBTouchKeyboard::kFieldTextX + 3 * 8 + 3), 3);  // left half of char 3
		TS_ASSERT_EQUALS(_core.fieldTapTarget(Kyra::EoBTouchKeyboard::kFieldTextX + 3 * 8 + 4), 4);  // right half
		TS_ASSERT_EQUALS(_core.fieldTapTarget(300), 5);   // clamps at len
		_core.setCursor(9, 10, 10);
		TS_ASSERT_EQUALS(_core.fieldTapTarget(300), 9);   // clamps at maxLen - 1
	}

	void test_field_tap_steps_from_fresh_cursor_only() {
		using namespace TouchKeyboardTest;
		_core.setCursor(5, 5, 10);
		tap(_core, fieldPoint(2), _now);
		TS_ASSERT(_core.hasCursorRequest());
		TS_ASSERT_EQUALS(pop().type, Common::TouchKeyboard::kActLeft);
		// No second step until the engine reports the resulting cursor.
		TS_ASSERT(!_core.hasAction());
		_core.setCursor(4, 5, 10);
		TS_ASSERT_EQUALS(pop().type, Common::TouchKeyboard::kActLeft);
		_core.setCursor(3, 5, 10);
		// A new tap retargets immediately, from the fresh cursor.
		tap(_core, fieldPoint(4), _now);
		TS_ASSERT_EQUALS(pop().type, Common::TouchKeyboard::kActRight);
		_core.setCursor(4, 5, 10);
		TS_ASSERT(!_core.hasAction());
		TS_ASSERT(!_core.hasCursorRequest());
	}

	void test_field_tap_cancelled_by_edits() {
		using namespace TouchKeyboardTest;
		_core.setCursor(5, 5, 10);
		tap(_core, fieldPoint(1), _now);
		tapKey(_core, kQ, _now);
		TS_ASSERT(!_core.hasCursorRequest());
		TS_ASSERT_EQUALS(pop().type, Common::TouchKeyboard::kActChar);
		_core.setCursor(6, 6, 10);
		TS_ASSERT(!_core.hasAction());

		tap(_core, fieldPoint(1), _now);
		tapKey(_core, kDel, _now);
		TS_ASSERT(!_core.hasCursorRequest());

		tap(_core, fieldPoint(1), _now);
		_core.cancelCursorRequest();
		TS_ASSERT(!_core.hasCursorRequest());
	}

	void test_queue_overflow_and_caret_behind_queue() {
		using namespace TouchKeyboardTest;
		for (int i = 0; i < Core::kQueueSize; ++i)
			tapKey(_core, kQ, _now);
		tapKey(_core, kW, _now);  // dropped: queue full
		int n = 0;
		Common::TouchKeyboard::Action a;
		while (_core.popAction(a)) {
			TS_ASSERT_EQUALS(a.ch, 'Q');
			++n;
		}
		TS_ASSERT_EQUALS(n, (int)Core::kQueueSize);

		// A caret target waits behind queued key actions.
		_core.setCursor(5, 5, 10);
		tapKey(_core, kE, _now);
		tap(_core, fieldPoint(1), _now);
		a = pop();
		TS_ASSERT_EQUALS(a.type, Common::TouchKeyboard::kActChar);
		TS_ASSERT(!_core.hasAction());  // waits for the cursor after the insert
		_core.setCursor(6, 6, 10);
		TS_ASSERT_EQUALS(pop().type, Common::TouchKeyboard::kActLeft);
	}

	void test_caret_at_current_position_waits_for_queued_edit() {
		using namespace TouchKeyboardTest;
		_core.setCursor(3, 5, 10);
		tapKey(_core, kE, _now);
		tap(_core, fieldPoint(3), _now);
		_core.setCursor(3, 5, 10);
		TS_ASSERT(_core.hasCursorRequest());
		TS_ASSERT_EQUALS(pop().type, Common::TouchKeyboard::kActChar);
		_core.setCursor(4, 6, 10);
		TS_ASSERT_EQUALS(pop().type, Common::TouchKeyboard::kActLeft);
	}

	void test_mixed_physical_edit_then_touch_char() {
		using namespace TouchKeyboardTest;
		static const Common::KeyCode editKeys[] = { Common::KEYCODE_LEFT, Common::KEYCODE_RIGHT, Common::KEYCODE_BACKSPACE };
		static const char *expected[] = { "BAC", "BCA", "BA" };

		for (int i = 0; i < 3; ++i) {
			_core.begin(&Kyra::EoBTouchKeyboard::kLayout, _now);
			StockLoopModel loop(_core, "BC", 10);
			if (editKeys[i] == Common::KEYCODE_RIGHT)
				loop._pos = 1;
			loop.pushKey(key(editKeys[i], editKeys[i] == Common::KEYCODE_BACKSPACE ? 8 : 0));
			tapKey(_core, kA, _now);

			// The physical edit completes its own outer iteration first.
			TS_ASSERT(loop.outerIteration());
			TS_ASSERT(_core.hasAction());
			// The touch character follows, exactly once, with a clear keycode.
			TS_ASSERT(loop.outerIteration());
			TS_ASSERT_EQUALS(loop._keyPressed.keycode, Common::KEYCODE_INVALID);
			TS_ASSERT(!loop.outerIteration());
			TS_ASSERT_EQUALS(Common::String(loop._dest), Common::String(expected[i]));
		}
	}

	void test_mixed_physical_char_and_touch_chars_keep_both() {
		using namespace TouchKeyboardTest;
		StockLoopModel loop(_core, "", 10);
		tapKey(_core, kQ, _now);
		tapKey(_core, kW, _now);
		loop.pushKey(key(Common::KEYCODE_x, 'X'));
		loop.run();
		TS_ASSERT_EQUALS(Common::String(loop._dest), Common::String("XQW"));
	}

	// The touch release is ahead of the serial key, so its character comes
	// first, exactly once (device run: touch GREG + serial OR gave GORREYGP).
	void test_touch_release_before_serial_char_keeps_order() {
		using namespace TouchKeyboardTest;
		StockLoopModel loop(_core, "", 10);
		loop.pushMouse();
		loop.pushKey(key(Common::KEYCODE_x, 'X'));
		tapKey(_core, kQ, _now);
		loop.run();
		TS_ASSERT_EQUALS(Common::String(loop._dest), Common::String("QX"));
	}

	void test_interleaved_touch_and_serial_chars_keep_arrival_order() {
		using namespace TouchKeyboardTest;
		StockLoopModel loop(_core, "", 10);
		// Touch A released, serial O and R queued behind it.
		tapKey(_core, kA, _now);
		loop.pushMouse();
		loop.pushKey(key(Common::KEYCODE_o, 'O'));
		loop.pushKey(key(Common::KEYCODE_r, 'R'));
		TS_ASSERT(loop.outerIteration());
		TS_ASSERT(loop.outerIteration());
		// Touch S is released after the serial keys.
		tapKey(_core, kS, _now);
		loop.run();
		TS_ASSERT_EQUALS(Common::String(loop._dest), Common::String("AORS"));
	}

	void test_ascii_zero_edit_before_serial_char_is_not_lost() {
		using namespace TouchKeyboardTest;
		static const Common::KeyCode edits[] = {
			Common::KEYCODE_LEFT, Common::KEYCODE_RIGHT, Common::KEYCODE_BACKSPACE
		};
		static const char *expected[] = { "AXQB", "AXQB", "AXQ" };
		for (uint i = 0; i < ARRAYSIZE(edits); ++i) {
			_core.begin(&Kyra::EoBTouchKeyboard::kLayout, _now);
			StockLoopModel loop(_core, "AB", 10);
			if (edits[i] == Common::KEYCODE_RIGHT)
				loop._pos = 0;
			loop.pushKey(key(edits[i], 0));
			loop.pushKey(key(Common::KEYCODE_x, 'X'));
			tapKey(_core, kQ, _now);
			loop.run();
			TS_ASSERT_EQUALS(Common::String(loop._dest), Common::String(expected[i]));
		}
	}

	void test_consecutive_ascii_zero_edits_each_complete() {
		using namespace TouchKeyboardTest;
		StockLoopModel loop(_core, "ABCD", 10);
		loop.pushKey(key(Common::KEYCODE_LEFT, 0));
		loop.pushKey(key(Common::KEYCODE_LEFT, 0));
		tapKey(_core, kQ, _now);
		loop.run();
		TS_ASSERT_EQUALS(Common::String(loop._dest), Common::String("ABQCD"));
	}

	void test_field_tap_moves_cursor_through_stock_loop() {
		using namespace TouchKeyboardTest;
		StockLoopModel loop(_core, "ABCDEF", 10);
		loop.outerIteration();  // idle pass refreshes the mirror
		tap(_core, fieldPoint(2), _now);
		loop.run();
		TS_ASSERT_EQUALS(loop._pos, 2);
		tapKey(_core, kZ, _now);
		tapKey(_core, kDone, _now);
		loop.run();
		TS_ASSERT_EQUALS(Common::String(loop._dest), Common::String("ABZCDEF"));
		TS_ASSERT(loop._done);
	}

	void test_serial_character_cancels_pending_field_tap() {
		using namespace TouchKeyboardTest;
		StockLoopModel loop(_core, "ABCD", 10);
		loop.outerIteration();
		tap(_core, fieldPoint(1), _now);
		loop.pushKey(key(Common::KEYCODE_x, 'X'));
		loop.run();
		TS_ASSERT_EQUALS(Common::String(loop._dest), Common::String("ABCDX"));
		TS_ASSERT_EQUALS(loop._pos, 5);
		TS_ASSERT(!_core.hasCursorRequest());
	}

	void test_unhandled_key_preserves_pending_field_tap() {
		using namespace TouchKeyboardTest;
		StockLoopModel loop(_core, "ABCD", 10);
		loop.outerIteration();
		tap(_core, fieldPoint(1), _now);
		loop.pushKey(key(Common::KEYCODE_F1, 0));
		loop.run();
		TS_ASSERT_EQUALS(loop._pos, 1);
	}

	void test_max_length_replaces_last_character() {
		using namespace TouchKeyboardTest;
		StockLoopModel loop(_core, "ABC", 3);
		tapKey(_core, kZ, _now);
		loop.run();
		TS_ASSERT_EQUALS(Common::String(loop._dest), Common::String("ABZ"));
	}

	void test_layout_bottom_row_and_collapsed_keys() {
		using namespace TouchKeyboardTest;
		const Common::TouchKeyboard::LayoutDef &l = Kyra::EoBTouchKeyboard::kLayout;
		for (uint8 p = 0; p < l.numPages; ++p) {
			TS_ASSERT_EQUALS(l.pages[p].keys[Kyra::EoBTouchKeyboard::kCancelKeyIndex].action, Common::TouchKeyboard::kActCancel);
			TS_ASSERT_EQUALS(l.pages[p].keys[kHide].action, Common::TouchKeyboard::kActHide);
			TS_ASSERT_EQUALS(l.pages[p].keys[kSpace].ch, ' ');
			TS_ASSERT_EQUALS(l.pages[p].keys[kDone].action, Common::TouchKeyboard::kActDone);
		}
		TS_ASSERT_EQUALS(l.collapsed->keys[Kyra::EoBTouchKeyboard::kCollapsedCancelIndex].action, Common::TouchKeyboard::kActCancel);
		TS_ASSERT_EQUALS(l.collapsed->keys[kCollapsedKeyboard].action, Common::TouchKeyboard::kActShow);
		// The collapsed keys stay below every caller's field and inside the underlay.
		for (uint16 i = 0; i < l.collapsed->numKeys; ++i) {
			const KeyDef &k = l.collapsed->keys[i];
			TS_ASSERT(l.panel.contains(Common::Rect(k.x, k.y, k.x + k.w, k.y + k.h)));
			TS_ASSERT(k.y >= 120);
		}
	}

	void test_context_initial_state() {
		using namespace TouchKeyboardTest;
		namespace EoBKb = Kyra::EoBTouchKeyboard;
		static const EoBKb::TextInputContext contexts[] = {
			EoBKb::kTextInputGeneric, EoBKb::kTextInputCharacterName, EoBKb::kTextInputManualCheck
		};
		static const bool collapsed[] = { false, false, true };
		static const bool cancel[] = { true, false, true };
		for (uint i = 0; i < ARRAYSIZE(contexts); ++i) {
			EoBKb::beginSession(_core, &EoBKb::kLayout, _now, contexts[i], EoBKb::kCancelKeyIndex, EoBKb::kCollapsedCancelIndex);
			TS_ASSERT_EQUALS(_core.isHidden(), collapsed[i]);
			TS_ASSERT_EQUALS(_core.page(), (uint8)EoBKb::kPageLetters);
			TS_ASSERT(_core.takePageDirty());
			for (uint8 p = 0; p < EoBKb::kLayout.numPages; ++p)
				TS_ASSERT_EQUALS(_core.isKeyEnabled(p, EoBKb::kCancelKeyIndex), cancel[i]);
			TS_ASSERT_EQUALS(_core.isKeyEnabled(Core::kCollapsedPage, EoBKb::kCollapsedCancelIndex), cancel[i]);
			TS_ASSERT(_core.isKeyEnabled(Core::kCollapsedPage, kCollapsedKeyboard));
			TS_ASSERT(!_core.hasAction());
		}
	}

	// HIDE and reopen never reach the caller: the draft, caret and page
	// survive repeated cycles, and only DONE ends the prompt, once.
	void test_hide_and_reopen_keep_the_session() {
		using namespace TouchKeyboardTest;
		StockLoopModel loop(_core, "AB", 15);
		_core.setReopenArea(manualCheckReopenArea());
		tapKey(_core, kPage, _now);
		tapKey(_core, kQ, _now);  // '1'
		loop.run();
		tap(_core, fieldPoint(1), _now);
		loop.run();
		TS_ASSERT_EQUALS(loop._pos, 1);

		for (int cycle = 0; cycle < 3; ++cycle) {
			_core.takePageDirty();
			tapKey(_core, kHide, _now);
			TS_ASSERT(_core.isHidden());
			TS_ASSERT(_core.takePageDirty());
			TS_ASSERT(!_core.hasAction());
			TS_ASSERT_EQUALS(loop.run(), 0);

			tap(_core, P(140, 107), _now);  // the caller's field
			TS_ASSERT(!_core.isHidden());
			TS_ASSERT(_core.takePageDirty());
			TS_ASSERT_EQUALS(_core.page(), (uint8)Kyra::EoBTouchKeyboard::kPageSymbols);
			TS_ASSERT_EQUALS(loop.run(), 0);
			TS_ASSERT(!loop._done && !loop._cancelled);
			TS_ASSERT_EQUALS(Common::String(loop._dest), Common::String("AB1"));
			TS_ASSERT_EQUALS(loop._pos, 1);
		}

		tapKey(_core, kW, _now);  // '2' at the caret
		tapKey(_core, kDone, _now);
		loop.run();
		TS_ASSERT(loop._done);
		TS_ASSERT_EQUALS(Common::String(loop._dest), Common::String("A2B1"));
		TS_ASSERT(!_core.hasAction());
	}

	void test_collapsed_keyboard_key_reopens() {
		using namespace TouchKeyboardTest;
		_core.setHidden(true);
		tapKey(_core, kCollapsedKeyboard, _now);
		TS_ASSERT(!_core.isHidden());
		TS_ASSERT(!_core.hasAction());
	}

	// While collapsed the prompt stays modal: every other press is absorbed,
	// and a reopen needs both down and up on the caller's field.
	void test_collapsed_absorbs_other_taps() {
		using namespace TouchKeyboardTest;
		_core.setReopenArea(manualCheckReopenArea());
		_core.setHidden(true);
		static const P absorbed[] = { P(150, 40), P(20, 99), P(300, 130), P(150, 185), P(0, 0), P(319, 199) };
		for (uint i = 0; i < ARRAYSIZE(absorbed); ++i) {
			_core.pointerDown(absorbed[i], _now);
			TS_ASSERT(_core.isCaptured());
			_core.pointerUp(absorbed[i], _now + 10);
			TS_ASSERT(_core.isHidden());
			TS_ASSERT(!_core.hasAction());
		}
		// Started outside the field, released on it: absorbed.
		_core.pointerDown(P(150, 40), _now);
		_core.pointerUp(P(140, 107), _now + 10);
		TS_ASSERT(_core.isHidden());
		// Started on the field, released off it: absorbed.
		_core.pointerDown(P(140, 107), _now);
		_core.pointerMove(P(150, 40), _now + 5);
		_core.pointerUp(P(150, 40), _now + 10);
		TS_ASSERT(_core.isHidden());
		// Slid off a collapsed key: nothing commits.
		_core.pointerDown(centre(_core, kCollapsedCancel), _now);
		TS_ASSERT_EQUALS(_core.pressedKey(), (int)kCollapsedCancel);
		_core.pointerMove(P(150, 40), _now + 5);
		TS_ASSERT_EQUALS(_core.pressedKey(), -1);
		_core.pointerUp(P(150, 40), _now + 10);
		TS_ASSERT(!_core.hasAction());
		TS_ASSERT(_core.isHidden());
	}

	// The reopening tap lands where the open keyboard has keys; it must not
	// also type one, and HIDE must not leave a key or repeat behind.
	void test_one_press_one_action() {
		using namespace TouchKeyboardTest;
		_core.setReopenArea(manualCheckReopenArea());
		const P overE = centre(_core, kE);
		TS_ASSERT(manualCheckReopenArea().contains(overE));

		tapKey(_core, kHide, _now);
		TS_ASSERT(!_core.isCaptured());
		TS_ASSERT_EQUALS(_core.pressedKey(), -1);
		tap(_core, overE, _now);
		TS_ASSERT(!_core.isHidden());
		TS_ASSERT(!_core.hasAction());
		TS_ASSERT(!_core.isCaptured());

		// A held DEL that repeated stops when released; HIDE leaves nothing to repeat.
		const P del = centre(_core, kDel);
		_core.pointerDown(del, _now);
		_core.update(_now + 400);
		TS_ASSERT_EQUALS(pop().type, Common::TouchKeyboard::kActBackspace);
		_now += 450;
		_core.pointerUp(del, _now);
		tapKey(_core, kHide, _now);
		_core.update(_now + 4000);
		TS_ASSERT(!_core.hasAction());

		// A press held across a visibility change is released without committing.
		_core.setHidden(false);
		_core.pointerDown(centre(_core, kQ), _now);
		_core.setHidden(true);
		TS_ASSERT(!_core.isCaptured());
		TS_ASSERT_EQUALS(_core.pressedKey(), -1);
		_core.pointerUp(centre(_core, kQ), _now + 10);
		_core.update(_now + 1000);
		TS_ASSERT(!_core.hasAction());
		TS_ASSERT(_core.isHidden());
	}

	void test_cancel_sends_escape_once_shown_and_collapsed() {
		using namespace TouchKeyboardTest;
		{
			StockLoopModel loop(_core, "AB", 15);
			tapKey(_core, kCancel, _now);
			TS_ASSERT_EQUALS(loop.run(), 1);
			TS_ASSERT(loop._cancelled);
			TS_ASSERT_EQUALS(loop._keyPressed.keycode, Common::KEYCODE_ESCAPE);
			TS_ASSERT(!_core.hasAction());
		}
		{
			_core.begin(&Kyra::EoBTouchKeyboard::kLayout, _now);
			_core.setHidden(true);
			StockLoopModel loop(_core, "AB", 15);
			tapKey(_core, kCollapsedCancel, _now);
			TS_ASSERT_EQUALS(loop.run(), 1);
			TS_ASSERT(loop._cancelled);
			TS_ASSERT_EQUALS(Common::String(loop._dest), Common::String("AB"));
			TS_ASSERT(!_core.hasAction());
		}
		{
			namespace EoBKb = Kyra::EoBTouchKeyboard;
			EoBKb::beginSession(_core, &EoBKb::kLayout, _now, EoBKb::kTextInputCharacterName, EoBKb::kCancelKeyIndex, EoBKb::kCollapsedCancelIndex);
			tapKey(_core, kCancel, _now);
			tapKey(_core, kHide, _now);
			tap(_core, centre(_core, kCollapsedCancel), _now);
			TS_ASSERT(!_core.hasAction());
		}
	}

	// Physical and serial keys edit the same draft while collapsed, including
	// Return and Escape with stock meaning.
	void test_physical_and_serial_keys_while_collapsed() {
		using namespace TouchKeyboardTest;
		_core.setHidden(true);
		StockLoopModel loop(_core, "AB", 15);
		loop.pushKey(key(Common::KEYCODE_x, 'X'));
		loop.pushKey(key(Common::KEYCODE_LEFT, 0));
		loop.pushKey(key(Common::KEYCODE_BACKSPACE, 8));
		loop.pushKey(key(Common::KEYCODE_y, 'Y'));
		loop.run();
		TS_ASSERT_EQUALS(Common::String(loop._dest), Common::String("AYX"));
		TS_ASSERT(_core.isHidden());
		loop.pushKey(key(Common::KEYCODE_RETURN, 13));
		loop.run();
		TS_ASSERT(loop._done);

		StockLoopModel esc(_core, "AB", 15);
		esc.pushKey(key(Common::KEYCODE_ESCAPE, 27));
		esc.run();
		TS_ASSERT(esc._cancelled);
	}

	void test_end_clears_held_and_collapsed_state() {
		using namespace TouchKeyboardTest;
		_core.pointerDown(centre(_core, kDel), _now);
		_core.update(_now + 400);
		_core.end();
		TS_ASSERT(!_core.isActive());
		TS_ASSERT(!_core.isCaptured());
		TS_ASSERT(!_core.hasAction());
		_core.update(_now + 2000);
		TS_ASSERT(!_core.hasAction());

		_core.begin(&Kyra::EoBTouchKeyboard::kLayout, _now);
		_core.setHidden(true);
		_core.end();
		_core.begin(&Kyra::EoBTouchKeyboard::kLayout, _now);
		TS_ASSERT(!_core.isHidden());
	}

	void test_text_entry_scope_signal() {
		using namespace TouchKeyboardTest;
		SignalLog log = {0, 0, Common::Rect(), false};
		Common::TextEntryInfo info;
		info.keyboardRect = Common::Rect(0, 60, 320, 200);
		info.engineKeyboard = true;

		{
			Common::TextEntryScope noListener(info);  // must be harmless
			TS_ASSERT(Common::isTextEntryActive());
		}
		TS_ASSERT(!Common::isTextEntryActive());

		Common::setTextEntryCallback(signalCallback, &log);
		{
			Common::TextEntryScope outer(info);
			TS_ASSERT_EQUALS(log.begins, 1);
			{
				Common::TextEntryScope inner(info);
				TS_ASSERT_EQUALS(log.begins, 1);
			}
			TS_ASSERT_EQUALS(log.ends, 0);
		}
		TS_ASSERT_EQUALS(log.ends, 1);
		TS_ASSERT(log.lastRect == Common::Rect(0, 60, 320, 200));
		TS_ASSERT(log.lastEngineKeyboard);
		Common::setTextEntryCallback(nullptr, nullptr);
	}

private:
	Common::TouchKeyboard::Core _core;
	uint32 _now;
};
