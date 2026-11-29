# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the production preference setter and resume policy against real markers.

Config persistence and engine/ESP interfaces are stubs. Saving and reloading
the application setting simulates reboot; resume record writes use
resume_state.c.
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
TITLE = "game=eob\npath=/sdcard/games/EOB\nsave=title\n"

STUB = r"""
#include <cerrno>
#include <cstdio>
#include <cstring>
#include <string>
#include "resume_state.h"
template<class T> T MAX(T a, T b) { return a > b ? a : b; }
namespace Common {
enum { kPlatformDOS, kPlatformPC98, kPlatformSegaCD };
struct String : std::string {
    using std::string::string;
};
struct ConfigManager {
    enum { kApplicationDomain, kTransientDomain };
};
}
struct Config {
    bool enabled = true, persisted = true, skipIntro = false;
    int slot = -1, flushes = 0;
    bool getBool(const char *, int = 0) { return enabled; }
    bool hasDefault(const char *) { return true; }
    int getInt(const char *) { return 120; }
    void setBool(const char *key, bool value, int) {
        if (std::strcmp(key, "game_autosave") == 0) enabled = value;
        else skipIntro = value;
    }
    void setInt(const char *, int value, int) { slot = value; }
    Common::String getActiveDomainName() { return "eob"; }
    void flushToDisk() { persisted = enabled; ++flushes; }
    void reload() { enabled = persisted; skipIntro = false; slot = -1; }
} ConfMan;
using esp_reset_reason_t = int;
int esp_reset_reason() { return 1; }
bool resetIsCrash(int) { return false; }
#define ESP_LOGW(...) ((void)0)
#define ESP_LOGI(...) ((void)0)
static std::string markerPath;
static const char *RESUME_MARKER_PATH;
static bool resumeArmed = false, gameAutosaveEnabled = true;
static char activeGame[RESUME_GAME_MAX] = "eob";
static char activePath[RESUME_PATH_MAX] = "/sdcard/games/EOB";
static void resumeAtTitle();
%(write)s
%(title)s
%(apply)s
%(save)s
struct ResumeEngine {
    Common::String getSaveStateName(int slot) {
        return slot == 999 ? "eob.999" : "eob.003";
    }
} engine, *g_engine = &engine;
struct Backend {
    %(select)s
} backend;
struct System {
    unsigned now = 230000;
    unsigned getMillis() { return now; }
    void applyBackendSettings() { applyGameAutosaveSetting(); }
} systemStub;
struct Engine {
    int _autosaveInterval = 120;
    unsigned _lastAutosaveTime = 0;
    System *_system = &systemStub;
    void setAutosaveInterval(int seconds);
};
%(interval)s
struct EoBCoreEngine : Engine {
    enum { GI_EOB1 = 1 };
    struct { int gameID = GI_EOB1, platform = Common::kPlatformDOS; } _flags;
    struct Sound {
        void enableMusic(bool) {}
        void enableSFX(bool) {}
    } *_sound = nullptr;
    bool _configNullSound = false;
    int _configHpBarGraphs, _configMouseBtSwap, _configADDRuleEnhancements,
        _configEnhancedReload, _configNPCPatch, _configAutomap, _configTouchControls,
        _configTouchLongPressMs, _configTouchMoveTolerance, _configTouchRepeatDelayMs,
        _configTouchRepeatStepMs, _configTouchRepeatTurnMs, _configTouchSwipeDistance,
        _configTouchSwipeMaxMs, _configTouchPadFlashMs, _configTouchMovePad, _configLoadMenuAutosave,
        _configQuitToTitle, _configSounds, _configMusic;
    void setGameAutosaveEnabled(bool enabled);
    void readSettings();
} vm;
%(set)s
%(read)s
extern "C" void start(const char *path, int enabled) {
    markerPath = path;
    RESUME_MARKER_PATH = markerPath.c_str();
    ConfMan = Config();
    ConfMan.enabled = ConfMan.persisted = enabled;
    gameAutosaveEnabled = true;
    resumeArmed = false;
    vm = EoBCoreEngine();
}
extern "C" void boot() {
    ConfMan.reload();
    gameAutosaveEnabled = true;
    resumeArmed = false;
    applyGameAutosaveSetting();
    backend.selectResumeSlot();
    vm = EoBCoreEngine();
    vm.readSettings();
}
extern "C" void toggle(int enabled) { vm.setGameAutosaveEnabled(enabled); }
extern "C" void committed(const char *name) {
    if (gameAutosaveEnabled) resumeArmed = true;
    resumeSaveCommitted(Common::String(name));
}
extern "C" int slot() { return ConfMan.slot; }
extern "C" int skip_intro() { return ConfMan.skipIntro; }
extern "C" int interval() { return vm._autosaveInterval; }
extern "C" int persisted() { return ConfMan.persisted; }
extern "C" int flushes() { return ConfMan.flushes; }
extern "C" unsigned last_attempt() { return vm._lastAutosaveTime; }
"""


class AutosavePreferenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        backend = (ROOT / "main/scummvm_backend.cpp").read_text()
        engine = (ROOT / "third_party/scummvm/engines/kyra/engine/eobcommon.cpp").read_text()
        base = (ROOT / "third_party/scummvm/engines/engine.cpp").read_text()
        shim = STUB % {
            "write": extract(backend, "static resume_write_t resumeWrite("),
            "title": extract(backend, "static void resumeAtTitle() {"),
            "apply": extract(backend, "static void applyGameAutosaveSetting() {"),
            "save": extract(backend, "static void resumeSaveCommitted("),
            "select": extract(backend, "void selectResumeSlot() {"),
            "set": extract(engine, "void EoBCoreEngine::setGameAutosaveEnabled("),
            "read": extract(engine, "void EoBCoreEngine::readSettings() {"),
            "interval": extract(base, "void Engine::setAutosaveInterval("),
        }
        cls.temp = tempfile.TemporaryDirectory()
        source = Path(cls.temp.name) / "preference.cpp"
        source.write_text(shim)
        obj = Path(cls.temp.name) / "resume.o"
        subprocess.run([shutil.which("cc") or "cc", "-std=c11", "-D_POSIX_C_SOURCE=200809L",
                        "-Wall", "-Wextra", "-Werror", "-fPIC", "-c",
                        str(ROOT / "main/resume_state.c"), "-o", str(obj)], check=True)
        library = Path(cls.temp.name) / "preference.so"
        subprocess.run([shutil.which("c++") or "c++", "-std=c++11", "-Wall", "-Wextra",
                        "-Werror", "-shared", "-fPIC", "-I", str(ROOT / "main"),
                        str(source), str(obj), "-o", str(library)], check=True)
        cls.lib = ctypes.CDLL(str(library))
        cls.lib.start.argtypes = [ctypes.c_char_p, ctypes.c_int]
        cls.lib.committed.argtypes = [ctypes.c_char_p]
        cls.lib.last_attempt.restype = ctypes.c_uint

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.marker = Path(self.temp.name) / "resume-save"
        self.manual = Path(self.temp.name) / "eob.003"
        self.manual.write_bytes(b"manual-save-kept")
        self.lib.start(str(self.marker).encode(), 1)

    def tearDown(self):
        self.assertEqual(self.manual.read_bytes(), b"manual-save-kept")
        self.temp.cleanup()

    def test_default_on_resumes_existing_autosave(self):
        self.marker.write_text("eob.999\n")
        self.lib.boot()
        self.assertEqual(self.lib.slot(), 999)

    def test_off_persists_and_ignores_existing_manual_resume_target(self):
        self.marker.write_text("eob.003\n")
        self.lib.toggle(0)
        self.assertEqual(self.lib.interval(), 0)
        self.assertEqual(self.lib.persisted(), 0)
        self.assertEqual(self.lib.flushes(), 1)
        self.lib.committed(b"/scummvm-data/saves/eob.003")
        self.assertEqual(self.marker.read_text(), TITLE)
        self.lib.boot()
        self.assertEqual((self.lib.slot(), self.lib.skip_intro()), (-1, 1))
        self.assertEqual(self.lib.interval(), 0)

    def test_off_boot_with_preexisting_resume_target_stays_at_title(self):
        self.lib.start(str(self.marker).encode(), 0)
        self.marker.write_text("eob.999\n")
        self.lib.boot()
        self.assertEqual((self.lib.slot(), self.lib.skip_intro()), (-1, 1))
        self.assertEqual(self.marker.read_text(), TITLE)

    def test_reenable_starts_new_period_and_does_not_resurrect_old_save(self):
        self.marker.write_text("eob.999\n")
        self.lib.toggle(0)
        self.lib.toggle(1)
        self.assertEqual(self.lib.interval(), 120)
        self.assertEqual(self.lib.last_attempt(), 230000)
        self.assertEqual(self.lib.persisted(), 1)
        self.lib.boot()
        self.assertEqual((self.lib.slot(), self.lib.skip_intro()), (-1, 1))
        self.lib.committed(b"/scummvm-data/saves/eob.003")
        self.lib.boot()
        self.assertEqual(self.lib.slot(), 3)

    def test_record_for_another_game_is_not_resumed(self):
        self.marker.write_text("game=eob2\npath=/sdcard/games/EOB2\nsave=eob.999\n")
        self.lib.boot()
        self.assertEqual((self.lib.slot(), self.lib.skip_intro()), (-1, 0))


if __name__ == "__main__":
    unittest.main()
