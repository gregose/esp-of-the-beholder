# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the production preference setter and last-save policy against real records.

Config persistence and engine/ESP interfaces are stubs. Saving and reloading
the application setting simulates reboot; tapping or holding a game in the
selector runs the backend's launch decision (#71 v3) with resume_state.c
writing real per-game records. Saves are files the harness never lets the
code alter.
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

FEATURE_STUB = r"""
#include <string>
static int effects;
static bool lastSaveRecordingArmed;
#define SAVE_STORAGE_DIR "/sdcard/beholder/saves"
static const char activeGame[] = "eob";
static void configureSaveSharing(const char *) {}
namespace Common { struct ConfigManager { enum { kTransientDomain }; }; }
struct Config {
    void registerDefault(const char *key, int) {
        effects |= std::string(key) == "autosave_period" ? 4 : 8;
    }
    void setBool(const char *key, bool, int) {
        std::string name(key);
        if (name == "autosave_retry_when_allowed") effects |= 16;
        else if (name == "eob_autosave_message") effects |= 32;
        else if (name == "eob_load_menu_autosave") effects |= 64;
    }
} ConfMan;
void memory_checkpoint(const char *) {}
void gameplaySaveCommitted(const std::string &) {}
void posixesp_watch_saves(const std::string &, void (*)(const std::string &)) {
    effects |= 1;
}
struct Base { virtual void engineInit() {} };
struct Backend : Base {
    void selectLastSaveSlot() { effects |= 2; }
    %(init)s
    void initDefaults() {
        %(defaults)s
    }
} backend;
extern "C" int setup() {
    effects = 0;
    lastSaveRecordingArmed = false;
    backend.initDefaults();
    backend.engineInit();
    return effects;
}
"""


class IndependentFeatureTests(unittest.TestCase):
    def test_build_feature_combinations_setup_only_their_own_paths(self):
        backend = (ROOT / "main/scummvm_backend.cpp").read_text()
        start = backend.index("#if CONFIG_BEHOLDER_GAME_AUTOSAVE")
        end = backend.index("#endif", start) + len("#endif")
        source = FEATURE_STUB % {
            "init": extract(backend, "void engineInit() override {"),
            "defaults": backend[start:end],
        }
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            path = root / "features.cpp"
            path.write_text(source)
            for autosave in (0, 1):
                for continuation in (0, 1):
                    with self.subTest(autosave=autosave, continuation=continuation):
                        library = root / f"features-{autosave}-{continuation}.so"
                        subprocess.run([
                            shutil.which("c++") or "c++", "-std=c++11", "-Wall",
                            "-Wextra", "-Werror", "-shared", "-fPIC",
                            f"-DCONFIG_BEHOLDER_GAME_AUTOSAVE={autosave}",
                            f"-DCONFIG_BEHOLDER_CONTINUE_LAST_SAVE={continuation}",
                            "-DCONFIG_BEHOLDER_AUTOSAVE_PERIOD_S=120",
                            "-DCONFIG_BEHOLDER_QUIT_TO_TITLE=0",
                            str(path), "-o", str(library),
                        ], check=True)
                        lib = ctypes.CDLL(str(library))
                        effects = lib.setup()
                        # Watcher and selection are separate from autosave
                        # defaults, retry, message and load-menu setup.
                        self.assertEqual(effects & 3, 3 if continuation else 0)
                        self.assertEqual(effects & 124, 124 if autosave else 0)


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
static int noticeCount = 0;
void boot_screen_notice(const char *, const char *) { ++noticeCount; }
static void stubLog(const char *, const char *, ...) {}
#define ESP_LOGW(...) stubLog(__VA_ARGS__)
#define ESP_LOGI(...) stubLog(__VA_ARGS__)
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
    int getAutosaveSlot() const { return 999; }
    Common::String getSaveStateName(int slot) {
        char name[32];
        snprintf(name, sizeof(name), "%%s.%%03d", ConfMan.game.c_str(), slot);
        return Common::String(name);
    }
    MetaEngine *getMetaEngine() { return &meta; }
} engine, *g_engine = &engine;
static std::string recordDir, legacyPath;
static const char *lastSaveDir, *legacyLastSave;
static bool lastSaveRecordingArmed = false, launchContinue = true;
static char activeGame[RESUME_GAME_MAX] = "eob";
static char activePath[RESUME_PATH_MAX] = "/sdcard/games/EOB";
%(write)s
%(save)s
%(usable)s
struct Backend {
    %(select)s
} backend;
struct System {
    unsigned now = 230000;
    unsigned getMillis() { return now; }
    void applyBackendSettings() {}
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
    lastSaveDir = recordDir.c_str();
    legacyLastSave = legacyPath.c_str();
    readable.clear();
    ConfMan = Config();
    ConfMan.enabled = ConfMan.persisted = enabled;
    vm = EoBCoreEngine();
}
extern "C" void set_readable(const char *name) { readable.push_back(name); }
extern "C" void unset_readable() { readable.clear(); }
/* A reset or power cycle, then a tap (or hold) on `game` in the selector: the
 * backend's initBackend and engineInit order. */
extern "C" void select_game(const char *game, int tap) {
    ConfMan.reload();
    ConfMan.game = game;
    snprintf(activeGame, sizeof(activeGame), "%%s", game);
    snprintf(activePath, sizeof(activePath), "%%s",
             strcmp(game, "eob2") ? "/sdcard/games/EOB" : "/sdcard/games/EOB2");
    launchContinue = tap;
    lastSaveRecordingArmed = false;
    noticeCount = 0;
    backend.selectLastSaveSlot();
    vm = EoBCoreEngine();
    vm.readSettings();
}
/* The engine allows saving (pollEvent). */
extern "C" void gameplay() { lastSaveRecordingArmed = true; }
/* Camp -> Quit Game reached the title in-process (pollEvent). */
extern "C" void camp_exit() { lastSaveRecordingArmed = false; }
extern "C" void toggle(int enabled) { vm.setGameAutosaveEnabled(enabled); }
extern "C" void committed(const char *name) { gameplaySaveCommitted(Common::String(name)); }
extern "C" int slot() { return ConfMan.slot; }
extern "C" int skip_intro() { return ConfMan.skipIntro; }
extern "C" int notices() { return noticeCount; }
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
            "write": extract(backend, "static resume_write_t writeLastSaveRecord("),
            "save": extract(backend, "static void gameplaySaveCommitted("),
            "usable": extract(backend, "static bool saveUsable("),
            "select": extract(backend, "void selectLastSaveSlot() {"),
            "set": extract(engine, "void EoBCoreEngine::setGameAutosaveEnabled("),
            "read": extract(engine, "void EoBCoreEngine::readSettings() {"),
            "interval": extract(base, "void Engine::setAutosaveInterval("),
        }
        cls.temp = tempfile.TemporaryDirectory()
        source = Path(cls.temp.name) / "preference.cpp"
        source.write_text(shim)
        objects = []
        for name in ("resume_state", "save_storage"):
            obj = Path(cls.temp.name) / f"{name}.o"
            # Records are written under the test's temporary directories.
            subprocess.run([shutil.which("cc") or "cc", "-std=c11", "-D_POSIX_C_SOURCE=200809L",
                            "-Wall", "-Wextra", "-Werror", "-fPIC", "-c",
                            f'-DSAVE_STORAGE_INTERNAL_ROOT="{tempfile.gettempdir()}"',
                            str(ROOT / f"main/{name}.c"), "-o", str(obj)], check=True)
            objects.append(str(obj))
        library = Path(cls.temp.name) / "preference.so"
        subprocess.run([shutil.which("c++") or "c++", "-std=c++11", "-Wall", "-Wextra",
                        "-Werror", "-shared", "-fPIC", "-I", str(ROOT / "main"),
                        str(source), *objects, "-o", str(library)], check=True)
        cls.lib = ctypes.CDLL(str(library))
        for name in ("start",):
            getattr(cls.lib, name).argtypes = [ctypes.c_char_p, ctypes.c_int]
        for name in ("committed", "set_readable"):
            getattr(cls.lib, name).argtypes = [ctypes.c_char_p]
        cls.lib.select_game.argtypes = [ctypes.c_char_p, ctypes.c_int]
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
        for name in ("eob.999", "eob.003", "eob2.999"):
            self.lib.set_readable(name.encode())

    def tearDown(self):
        self.temp.cleanup()

    def tap(self, game="eob"):
        """Slot loaded, whether the title replaces the intro, notices shown."""
        self.lib.select_game(game.encode(), 1)
        return self.lib.slot(), self.lib.skip_intro(), self.lib.notices()

    def hold(self, game="eob"):
        self.lib.select_game(game.encode(), 0)
        return self.lib.slot(), self.lib.skip_intro(), self.lib.notices()

    def commit(self, name):
        self.lib.committed(f"/scummvm-data/saves/{name}".encode())

    def test_tap_continues_the_last_written_save_manual_or_autosave(self):
        self.eob.write_text(record("eob.999"))
        self.assertEqual(self.tap(), (999, 0, 0))
        self.lib.gameplay()
        self.commit("eob.003")
        self.assertEqual(self.eob.read_text(), record("eob.003"))
        self.assertEqual(self.tap(), (3, 0, 0))
        self.lib.gameplay()
        self.commit("eob.999")
        self.assertEqual(self.tap(), (999, 0, 0))

    def test_hold_starts_normally_and_keeps_the_record(self):
        self.eob.write_text(record("eob.003"))
        self.assertEqual(self.hold(), (-1, 0, 0))
        self.assertEqual(self.eob.read_text(), record("eob.003"))
        # Saves from a held start are recorded as usual.
        self.lib.gameplay()
        self.commit("eob.999")
        self.assertEqual(self.tap(), (999, 0, 0))

    def test_saves_are_recorded_whatever_game_auto_save_says(self):
        self.lib.start(str(self.dir).encode(), 0)
        self.lib.set_readable(b"eob.003")
        self.assertEqual(self.tap(), (-1, 0, 0))
        self.assertEqual(self.lib.interval(), 0)  # the setting still stops autosaving
        self.lib.gameplay()
        self.commit("eob.003")
        self.assertEqual(self.tap(), (3, 0, 0))

    def test_selector_loading_is_the_same_with_game_auto_save_off_or_on(self):
        # The setting only changes the periodic autosave interval.
        for enabled, interval in ((0, 0), (1, 120)):
            with self.subTest(game_auto_save=enabled):
                self.eob.unlink(missing_ok=True)
                self.lib.start(str(self.dir).encode(), enabled)
                for name in ("eob.999", "eob.003"):
                    self.lib.set_readable(name.encode())
                self.assertEqual(self.hold(), (-1, 0, 0))
                self.assertEqual(self.lib.interval(), interval)
                self.lib.gameplay()
                self.commit("eob.003")
                self.assertEqual(self.eob.read_text(), record("eob.003"))
                self.assertEqual(self.tap(), (3, 0, 0))
                self.assertEqual(self.lib.interval(), interval)
                self.lib.gameplay()
                self.commit("eob.999")
                self.assertEqual(self.tap(), (999, 0, 0))
                self.assertEqual(self.hold(), (-1, 0, 0))
                self.assertEqual(self.eob.read_text(), record("eob.999"))

    def test_toggling_game_auto_save_keeps_the_last_save(self):
        self.eob.write_text(record("eob.003"))
        self.tap()
        self.lib.gameplay()
        self.lib.toggle(0)
        self.assertEqual((self.lib.interval(), self.lib.persisted(), self.lib.flushes()), (0, 0, 1))
        self.lib.toggle(1)
        self.assertEqual((self.lib.interval(), self.lib.last_attempt()), (120, 230000))
        self.assertEqual(self.eob.read_text(), record("eob.003"))
        self.assertEqual(self.tap(), (3, 0, 0))

    def test_saves_before_gameplay_are_not_recorded(self):
        self.lib.unset_readable()
        self.tap()
        self.commit("eob.000")  # e.g. Quick Start Party import
        self.assertFalse(self.eob.exists())
        self.lib.gameplay()
        self.lib.camp_exit()  # back at the title; a new party import is ignored too
        self.commit("eob.000")
        self.assertFalse(self.eob.exists())

    def test_camp_exit_keeps_the_record_and_a_later_tap_loads_it(self):
        self.eob.write_text(record("eob.003"))
        self.assertEqual(self.tap(), (3, 0, 0))
        self.lib.gameplay()
        self.commit("eob.999")
        self.lib.camp_exit()
        self.assertEqual(self.eob.read_text(), record("eob.999"))
        self.assertEqual(self.tap(), (999, 0, 0))

    def test_every_tap_tries_the_save_again(self):
        # No attempt marker or crash skip: reset before gameplay, tap again.
        self.eob.write_text(record("eob.999", attempt=True))
        self.assertEqual(self.tap(), (999, 0, 0))
        self.assertEqual(self.tap(), (999, 0, 0))
        self.assertEqual(self.eob.read_text(), record("eob.999", attempt=True))

    def test_missing_or_unreadable_save_opens_the_title_with_a_notice(self):
        self.eob.write_text(record("eob.003"))
        self.lib.unset_readable()
        self.lib.set_readable(b"eob.999")  # the autosave does not replace it silently
        self.assertEqual(self.tap(), (-1, 1, 1))
        self.assertEqual(self.eob.read_text(), record("eob.003"))
        self.assertEqual(self.hold(), (-1, 0, 0))

    def test_save_named_for_another_target_opens_the_title(self):
        self.eob.write_text(record("eob2.999"))
        self.assertEqual(self.tap(), (-1, 1, 1))

    def test_no_save_yet_starts_normally(self):
        self.lib.unset_readable()
        self.assertEqual(self.tap(), (-1, 0, 0))
        self.assertFalse(self.eob.exists())

    def test_migration_uses_an_existing_autosave(self):
        # No record, or a #68 / v2 "title" marker: the existing autosave.
        self.assertEqual(self.tap(), (999, 0, 0))
        self.legacy.write_text("title\n")
        self.assertEqual(self.tap(), (999, 0, 0))
        self.eob.write_text(record("title"))
        self.assertEqual(self.tap(), (999, 0, 0))

    def test_records_are_per_game_and_legacy_serves_its_own_game(self):
        self.legacy.write_text(record("eob.003"))
        self.assertEqual(self.tap("eob"), (3, 0, 0))
        self.assertEqual(self.tap("eob2"), (999, 0, 0))  # eob2's own autosave
        self.lib.gameplay()
        self.commit("eob2.999")
        self.assertEqual(self.eob2.read_text(), record("eob2.999", "eob2"))
        self.assertFalse(self.eob.exists())
        self.assertEqual(self.tap("eob"), (3, 0, 0))
        self.lib.unset_readable()
        self.assertEqual(self.tap("eob2"), (-1, 1, 1))


if __name__ == "__main__":
    unittest.main()
