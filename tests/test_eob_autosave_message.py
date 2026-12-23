# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the production autosave scheduler and EOB notification wrapper (#68, #83).

The save writer and player message renderer are stubs; the extracted production
methods decide whether to save and notify, preserving error propagation.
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
SCUMMVM = ROOT / "third_party/scummvm"
FAILED = 1000

STUB = r"""
#include <cstring>
#include <string>
#include <vector>
namespace Common {
enum { kNoError = 0, kUnknownError = 1 };
struct Error {
    int code;
    Error(int value) : code(value) {}
    int getCode() const { return code; }
};
using String = std::string;
inline String convertFromU32String(const char *value) { return value; }
}
#define _(value) value
struct Config {
    bool message = false;
    bool hasKey(const char *) { return true; }
    bool getBool(const char *key) {
        return std::strcmp(key, "eob_autosave_message") == 0 ? message : true;
    }
} ConfMan;
struct System {
    int errors = 0;
    unsigned getMillis() { return 120000; }
    void displayMessageOnOSD(const char *) { ++errors; }
} systemStub, *g_system = &systemStub;
class Engine {
public:
    bool _autoSaving = false, allowed = true;
    int _autosaveInterval = 120;
    unsigned _lastAutosaveTime = 0;
    System *_system = &systemStub;
    virtual ~Engine() = default;
    int getAutosaveSlot() { return 999; }
    bool canSaveAutosaveCurrently() { return allowed; }
    bool warnBeforeOverwritingAutosave() { return true; }
    virtual Common::Error saveGameState(int, const Common::String &, bool) = 0;
    void saveAutosaveIfEnabled();
};
class KyraEngine_v1 : public Engine {
public:
    int writes = 0, saveResult = Common::kNoError;
    Common::Error saveGameState(int, const Common::String &, bool) override {
        ++writes;
        return saveResult;
    }
};
class EoBCoreEngine : public KyraEngine_v1 {
public:
    std::vector<std::string> messages;
    Common::Error saveGameState(int, const Common::String &, bool) override;
    void restParty_displayWarning(const char *message) { messages.emplace_back(message); }
};
%(scheduler)s
%(save)s
static const int FAILED = 1000;
extern "C" int run_save(int enabled, int autosave, int success, int allowed, int repeats, int interval,
                       int *writes, int *errors, int *result, int *busy) {
    ConfMan.message = enabled;
    systemStub.errors = 0;
    EoBCoreEngine vm;
    vm.allowed = allowed;
    vm._autosaveInterval = interval;
    vm.saveResult = success ? Common::kNoError : Common::kUnknownError;
    *result = 0;
    for (int i = 0; i < repeats; ++i) {
        if (autosave)
            vm.saveAutosaveIfEnabled();
        else
            *result = vm.saveGameState(3, "Manual", false).getCode();
    }
    *writes = vm.writes;
    *errors = systemStub.errors;
    *busy = vm._autoSaving;
    int shown = 0;
    for (const auto &message : vm.messages) {
        if (message == "Game autosaved") shown += 1;
        else if (message == "Autosave failed: check SD card") shown += FAILED;
        else return -1;
    }
    return shown;
}
"""


class AutosaveMessageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        scheduler = (SCUMMVM / "engines/engine.cpp").read_text()
        save = (SCUMMVM / "engines/kyra/gui/saveload_eob.cpp").read_text()
        shim = STUB % {
            "scheduler": extract(scheduler, "void Engine::saveAutosaveIfEnabled() {"),
            "save": extract(save, "Common::Error EoBCoreEngine::saveGameState("),
        }
        cls.temp = tempfile.TemporaryDirectory()
        source = Path(cls.temp.name) / "autosave.cpp"
        source.write_text(shim)
        library = Path(cls.temp.name) / "autosave.so"
        subprocess.run([shutil.which("c++") or "c++", "-std=c++11", "-Wall", "-Wextra",
                        "-Werror", "-shared", "-fPIC", str(source), "-o", str(library)],
                       check=True)
        cls.lib = ctypes.CDLL(str(library))
        cls.lib.run_save.argtypes = [ctypes.c_int] * 6 + [ctypes.POINTER(ctypes.c_int)] * 4

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def run_save(self, enabled=True, autosave=True, success=True, allowed=True, repeats=1, interval=120):
        writes, errors, result, busy = (ctypes.c_int() for _ in range(4))
        messages = self.lib.run_save(enabled, autosave, success, allowed, repeats, interval,
                                     ctypes.byref(writes), ctypes.byref(errors),
                                     ctypes.byref(result), ctypes.byref(busy))
        self.assertEqual(busy.value, 0)
        return messages, writes.value, errors.value, result.value

    def test_successful_repeated_autosaves_each_notify(self):
        self.assertEqual(self.run_save(repeats=3), (3, 3, 0, 0))

    def test_failed_autosave_says_so_in_the_message_window(self):
        # #83: saves live on the card; a missing or full card must be visible.
        self.assertEqual(self.run_save(success=False), (FAILED, 1, 1, 0))
        self.assertEqual(self.run_save(success=False, enabled=False), (0, 1, 1, 0))

    def test_manual_saves_do_not_notify_and_keep_result(self):
        self.assertEqual(self.run_save(autosave=False), (0, 1, 0, 0))
        self.assertEqual(self.run_save(autosave=False, success=False), (0, 1, 0, 1))

    def test_disallowed_autosave_is_deferred_without_message(self):
        self.assertEqual(self.run_save(allowed=False, repeats=3), (0, 0, 0, 0))

    def test_option_off_preserves_silent_autosave(self):
        self.assertEqual(self.run_save(enabled=False), (0, 1, 0, 0))

    def test_zero_period_disables_due_autosaves_without_disabling_manual_saves(self):
        self.assertEqual(self.run_save(interval=0, repeats=3), (0, 0, 0, 0))
        self.assertEqual(self.run_save(interval=0, autosave=False), (0, 1, 0, 0))


if __name__ == "__main__":
    unittest.main()
