# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the actual EOB go() title-exit path with stubbed engine services."""

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_eob_memorize_menu import extract  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
HARNESS = r"""
#include <cassert>

namespace Common {
enum { kPlatformSegaCD, kNoError };
struct Error {
    Error(int = kNoError) {}
    int getCode() const { return kNoError; }
};
}
struct Debugger_EoB { void initialize() {} };
struct Screen {
    void setFont(int) {}
    void setTransparentMouseCursor() {}
    void setMouseCursor(int, int, int) {}
    void showMouse() {}
};
struct Text { void removePageBreakFlag() {} };
struct GUI { bool runLoadMenu(int, int, bool) { return false; } };
struct Sound { void selectAudioResourceSet(int) {} };
struct Config {
    bool getBool(const char *) { return false; }
    void setBool(const char *, bool) {}
    void flushToDisk() {}
} ConfMan;
void error(const char *, int) {}

struct EoBCoreEngine {
    Debugger_EoB debugger;
    Screen screen, *_screen = &screen;
    Text text, *_txt = &text;
    GUI gui, *_gui = &gui;
    Sound sound, *_sound = &sound;
    struct { int platform = 1; } _flags;
    int _titleFont = 0, _gameToLoad = -1, _itemIconShapes[1] = {0};
    bool _configTouchControls = true, _returnedToTitle = false;
    bool _playFinale = false, _returnToTitleRequested = false;
    bool quitting = false;
    int quitCalls = 0;
    enum { kMusicFinale };
    Debugger_EoB *getDebugger() { return &debugger; }
    void loadItemsAndDecorationsShapes() {}
    void importOriginalSaveFile(int) {}
    void loadItemDefs() {}
    void startupLoad() {}
    Common::Error loadGameState(int) { return Common::Error(); }
    void startupReset() {}
    void resetGameStateForNewParty() {}
    bool startCharacterGeneration(bool) { return false; }
    void startupNew() {}
    bool startPartyTransfer() { return false; }
    void runLoop() {}
    void saveGameStateIntern(int, int, int) {}
    void seq_playFinale() {}
    void returnToTitle() {}
    bool shouldQuit() const { return quitting; }
    void quitGame() { ++quitCalls; quitting = true; }
    int mainMenu() { return -5; }
    Common::Error go();
};

%(go)s

int main() {
    EoBCoreEngine exited;
    exited.go();
    assert(exited.quitting && exited.quitCalls == 1);
    EoBCoreEngine alreadyQuit;
    alreadyQuit.quitting = true;
    alreadyQuit.go();
    assert(alreadyQuit.quitCalls == 0);
}
"""


class EobTitleExitTests(unittest.TestCase):
    def test_title_exit_signals_quit_once(self):
        source = (ROOT / "third_party/scummvm/engines/kyra/engine/eobcommon.cpp").read_text()
        function = extract(source, "Common::Error EoBCoreEngine::go() {")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            (path / "exit.cpp").write_text(HARNESS % {"go": function})
            subprocess.run([shutil.which("c++") or "c++", "-std=c++11", "-DESP_PLATFORM",
                            "-Wall", "-Wextra", "-Werror", str(path / "exit.cpp"),
                            "-o", str(path / "exit")], check=True)
            subprocess.run([str(path / "exit")], check=True)


if __name__ == "__main__":
    unittest.main()
