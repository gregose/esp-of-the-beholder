# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the production preference setter and resume policy against real records.

Config persistence and engine/ESP interfaces are stubs. Saving and reloading
the application setting simulates reboot; choosing a game in the selector
runs the backend's selection-time decision (#71) with resume_state.c writing
real per-game records. Saves are files the harness never lets the code alter.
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


def record(save, game="eob", attempt=False):
    path = "/sdcard/games/EOB2" if game == "eob2" else "/sdcard/games/EOB"
    return f"game={game}\npath={path}\nsave={save}\n" + ("attempt=1\n" if attempt else "")

STUB = r"""
#include <cerrno>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <vector>
#include "resume_state.h"
template<class T> T MAX(T a, T b) { return a > b ? a : b; }
namespace Common {
enum { kPlatformDOS, kPlatformPC98, kPlatformSegaCD };
struct String : std::string {
    using std::string::string;
    String(const std::string &s) : std::string(s) {}
};
struct ConfigManager {
    enum { kApplicationDomain, kTransientDomain };
};
}
struct Config {
    bool enabled = true, persisted = true, skipIntro = false;
    int slot = -1, flushes = 0;
    std::string game = "eob";
    bool getBool(const char *, int = 0) { return enabled; }
    bool hasDefault(const char *) { return true; }
    int getInt(const char *) { return 120; }
    void setBool(const char *key, bool value, int) {
        if (std::strcmp(key, "game_autosave") == 0) enabled = value;
        else skipIntro = value;
    }
    void setInt(const char *, int value, int) { slot = value; }
    Common::String getActiveDomainName() { return game; }
    void flushToDisk() { persisted = enabled; ++flushes; }
    void reload() { enabled = persisted; skipIntro = false; slot = -1; }
} ConfMan;
using esp_reset_reason_t = int;
static int crashReset = 0;
int esp_reset_reason() { return crashReset; }
bool resetIsCrash(int reason) { return reason != 0; }
#define ESP_LOGW(...) ((void)0)
#define ESP_LOGI(...) ((void)0)
struct SaveStateDescriptor {
    int slot;
    int getSaveSlot() const { return slot; }
};
// Readable saves per target, as the engine's listSaves reports them.
static std::vector<std::string> readable;
struct MetaEngine {
    std::vector<SaveStateDescriptor> listSaves(const char *target) const {
        std::vector<SaveStateDescriptor> list;
        for (const std::string &name : readable) {
            const size_t dot = name.rfind('.');
            if (name.compare(0, dot, target) == 0) list.push_back({atoi(name.c_str() + dot + 1)});
        }
        return list;
    }
} meta;
struct ResumeEngine {
    Common::String getSaveStateName(int slot) {
        char name[32];
        snprintf(name, sizeof(name), "%%s.%%03d", ConfMan.game.c_str(), slot);
        return Common::String(name);
    }
    MetaEngine *getMetaEngine() { return &meta; }
} engine, *g_engine = &engine;
static std::string recordDir, legacyPath;
static const char *resumeDir, *resumeLegacy;
static bool resumeArmed = false, gameAutosaveEnabled = true, resumeAttempt = false;
static char resumeSave[RESUME_NAME_MAX];
static char activeGame[RESUME_GAME_MAX] = "eob";
static char activePath[RESUME_PATH_MAX] = "/sdcard/games/EOB";
static void resumeDropTarget();
%(apply)s
%(write)s
%(save)s
%(drop)s
%(reached)s
%(usable)s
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
extern "C" void start(const char *dir, int enabled) {
    recordDir = dir;
    legacyPath = recordDir + "/resume-save";
    resumeDir = recordDir.c_str();
    resumeLegacy = legacyPath.c_str();
    readable.clear();
    ConfMan = Config();
    ConfMan.enabled = ConfMan.persisted = enabled;
    vm = EoBCoreEngine();
}
extern "C" void set_readable(const char *name) { readable.push_back(name); }
extern "C" void unset_readable() { readable.clear(); }
extern "C" void set_crash(int crash) { crashReset = crash; }
/* A reset or power cycle followed by choosing `game` in the selector: the
 * backend's initBackend and engineInit order. */
extern "C" void select_game(const char *game) {
    ConfMan.reload();
    ConfMan.game = game;
    snprintf(activeGame, sizeof(activeGame), "%%s", game);
    snprintf(activePath, sizeof(activePath), "%%s",
             strcmp(game, "eob2") ? "/sdcard/games/EOB" : "/sdcard/games/EOB2");
    gameAutosaveEnabled = ConfMan.getBool("game_autosave");
    resumeArmed = resumeAttempt = false;
    applyGameAutosaveSetting();
    backend.selectResumeSlot();
    vm = EoBCoreEngine();
    vm.readSettings();
}
extern "C" void gameplay() { if (gameAutosaveEnabled && !resumeArmed) resumeGameplayReached(); }
/* Camp -> Quit Game reached the title in-process (pollEvent). */
extern "C" void camp_exit() { resumeArmed = false; }
extern "C" void toggle(int enabled) { vm.setGameAutosaveEnabled(enabled); }
extern "C" void committed(const char *name) { resumeSaveCommitted(Common::String(name)); }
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
            "apply": extract(backend, "static void applyGameAutosaveSetting() {"),
            "write": extract(backend, "static resume_write_t resumeWrite("),
            "save": extract(backend, "static void resumeSaveCommitted("),
            "drop": extract(backend, "static void resumeDropTarget() {"),
            "reached": extract(backend, "static void resumeGameplayReached() {"),
            "usable": extract(backend, "static bool saveUsable("),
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
        for name in ("start",):
            getattr(cls.lib, name).argtypes = [ctypes.c_char_p, ctypes.c_int]
        for name in ("committed", "select_game", "set_readable"):
            getattr(cls.lib, name).argtypes = [ctypes.c_char_p]
        cls.lib.last_attempt.restype = ctypes.c_uint

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.dir = Path(self.temp.name)
        self.eob = self.dir / "resume-eob"
        self.eob2 = self.dir / "resume-eob2"
        self.legacy = self.dir / "resume-save"
        self.lib.start(str(self.dir).encode(), 1)
        self.lib.set_crash(0)
        for name in ("eob.999", "eob.003", "eob2.999"):
            self.lib.set_readable(name.encode())

    def tearDown(self):
        self.temp.cleanup()

    def select(self, game="eob"):
        self.lib.select_game(game.encode())
        self.assertEqual(self.lib.skip_intro(), 0)  # the intro is never skipped at boot
        return self.lib.slot()

    def commit(self, name):
        self.lib.committed(f"/scummvm-data/saves/{name}".encode())

    def test_on_with_usable_autosave_resumes_and_clears_the_attempt(self):
        self.eob.write_text(record("eob.999"))
        self.assertEqual(self.select(), 999)
        self.assertEqual(self.eob.read_text(), record("eob.999", attempt=True))
        self.lib.gameplay()
        self.assertEqual(self.eob.read_text(), record("eob.999"))
        # A reset during play: the next selection resumes again.
        self.assertEqual(self.select(), 999)

    def test_failed_resume_is_not_retried_and_a_new_save_rearms_it(self):
        self.eob.write_text(record("eob.999"))
        self.assertEqual(self.select(), 999)
        # Reset before gameplay (load error or power cut): no retry loop.
        self.assertEqual(self.select(), -1)
        self.assertEqual(self.select(), -1)
        self.assertEqual(self.eob.read_text(), record("eob.999", attempt=True))
        self.lib.gameplay()
        self.commit("eob.999")
        self.assertEqual(self.eob.read_text(), record("eob.999"))
        self.assertEqual(self.select(), 999)

    def test_missing_or_unreadable_save_starts_normally_and_keeps_the_record(self):
        self.eob.write_text(record("eob.999"))
        self.lib.unset_readable()
        self.assertEqual(self.select(), -1)
        self.assertEqual(self.eob.read_text(), record("eob.999"))

    def test_crash_reset_skips_one_resume_without_marking_an_attempt(self):
        self.eob.write_text(record("eob.999"))
        self.lib.set_crash(1)
        self.assertEqual(self.select(), -1)
        self.lib.set_crash(0)
        self.assertEqual(self.eob.read_text(), record("eob.999"))
        self.assertEqual(self.select(), 999)

    def test_camp_exit_does_not_reload_and_a_later_selection_reevaluates(self):
        self.eob.write_text(record("eob.999"))
        self.assertEqual(self.select(), 999)
        self.lib.gameplay()
        self.lib.camp_exit()
        # Saves made before gameplay is reached again (e.g. party import) are ignored.
        self.commit("eob.000")
        self.assertEqual(self.eob.read_text(), record("eob.999"))
        self.assertEqual(self.select(), 999)

    def test_manual_save_from_gameplay_becomes_the_resume_target(self):
        self.assertEqual(self.select(), -1)
        self.lib.gameplay()
        self.commit("eob.003")
        self.assertEqual(self.select(), 3)

    def test_off_starts_normally_without_rewriting_the_record(self):
        self.lib.start(str(self.dir).encode(), 0)
        for name in ("eob.999",):
            self.lib.set_readable(name.encode())
        self.eob.write_text(record("eob.999"))
        self.assertEqual(self.select(), -1)
        self.assertEqual(self.lib.interval(), 0)
        self.assertEqual(self.eob.read_text(), record("eob.999"))
        self.lib.gameplay()
        self.commit("eob.003")
        self.assertEqual(self.eob.read_text(), record("eob.999"))

    def test_off_persists_and_drops_the_resume_target(self):
        self.eob.write_text(record("eob.003"))
        self.assertEqual(self.select(), 3)
        self.lib.gameplay()
        self.lib.toggle(0)
        self.assertEqual(self.lib.interval(), 0)
        self.assertEqual(self.lib.persisted(), 0)
        self.assertEqual(self.lib.flushes(), 1)
        self.commit("eob.003")
        self.assertEqual(self.eob.read_text(), TITLE)
        self.assertEqual(self.select(), -1)
        self.assertEqual(self.lib.interval(), 0)

    def test_reenable_starts_new_period_and_does_not_resurrect_old_save(self):
        self.eob.write_text(record("eob.999"))
        self.select()
        self.lib.gameplay()
        self.lib.toggle(0)
        self.lib.toggle(1)
        self.assertEqual(self.lib.interval(), 120)
        self.assertEqual(self.lib.last_attempt(), 230000)
        self.assertEqual(self.lib.persisted(), 1)
        self.assertEqual(self.select(), -1)
        self.lib.gameplay()
        self.commit("eob.003")
        self.assertEqual(self.select(), 3)

    def test_records_are_per_game(self):
        self.eob.write_text(record("eob.999"))
        self.assertEqual(self.select("eob2"), -1)
        self.assertFalse(self.eob2.exists())
        self.lib.gameplay()
        self.commit("eob2.999")
        self.assertEqual(self.eob2.read_text(), record("eob2.999", "eob2"))
        self.assertEqual(self.eob.read_text(), record("eob.999"))
        self.assertEqual(self.select("eob2"), 999)
        self.assertEqual(self.select("eob"), 999)

    def test_legacy_record_resumes_its_own_game_only(self):
        self.legacy.write_text(record("eob.999"))
        self.assertEqual(self.select("eob2"), -1)
        self.assertEqual(self.select("eob"), 999)
        self.assertTrue(self.legacy.exists())
        self.assertEqual(self.eob.read_text(), record("eob.999", attempt=True))
        self.legacy.write_text("title\\n")
        self.eob.unlink()
        self.assertEqual(self.select("eob"), -1)

    def test_save_named_for_another_target_is_unusable(self):
        self.eob.write_text(record("eob2.999"))
        self.assertEqual(self.select(), -1)


if __name__ == "__main__":
    unittest.main()
