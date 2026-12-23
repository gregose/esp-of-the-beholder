# SPDX-License-Identifier: GPL-3.0-or-later
"""Check save sharing between EOB and EOB II on the card (#83).

The backend's ``configureSaveSharing`` (``main/scummvm_backend.cpp``) runs with
the production original-save import check from ``EoBCoreEngine::go``
(``eobcommon.cpp``) and ``TransferPartyWiz::transferFileDialogue``
(``chargen.cpp``). The configuration manager is a stub that follows
ScummVM's lookup order (transient, active target, defaults) and starts like
every handheld launch: only the temporary, unsaved target that
``--auto-detect`` creates for the selected game. Menus, screens and the save
folder are stubs.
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

STUB = r"""
#include <cstring>
#include <map>
#include <set>
#include <string>
#include <vector>

namespace Common {
struct String : std::string {
    String() {}
    String(const char *value) : std::string(value) {}
    String(const std::string &value) : std::string(value) {}
    bool equals(const char *value) const { return *this == value; }
};
template<class T> using Array = std::vector<T>;
enum Platform { kPlatformDOS, kPlatformSegaCD };
struct ConfigManager {
    static const char *const kTransientDomain;
    struct Entry { String _key; };
    using DomainMap = std::vector<Entry>;
    std::map<std::string, std::map<std::string, std::string>> domains;
    std::map<std::string, std::string> transient, defaults;
    std::string active;
    int flushes = 0;

    std::string lookup(const std::string &key) {
        if (transient.count(key)) return transient[key];
        if (domains[active].count(key)) return domains[active][key];
        return defaults[key];
    }
    bool getBool(const char *key) { return lookup(key) == "true"; }
    void setBool(const char *key, bool value) { domains[active][key] = value ? "true" : "false"; }
    void setBool(const char *key, bool value, const char *domain) {
        (domain == kTransientDomain ? transient : domains[domain])[key] = value ? "true" : "false";
    }
    void set(const char *key, const char *value, const char *domain) { domains[domain][key] = value; }
    String get(const char *key, const String &domain) {
        return domains.count(domain) && domains[domain].count(key) ? domains[domain][key] : "";
    }
    bool hasGameDomain(const char *domain) { return domains.count(domain) != 0; }
    void addGameDomain(const char *domain) { domains[domain]; }
    DomainMap getGameDomains() {
        DomainMap result;
        for (const auto &domain : domains) result.push_back({domain.first});
        return result;
    }
    void flushToDisk() { ++flushes; }
};
const char *const ConfigManager::kTransientDomain = "__TRANSIENT";
}
static Common::ConfigManager ConfMan;

namespace Common { struct InSaveFile {}; }
using Common::InSaveFile;
struct SaveFileManager {
    std::set<std::string> files;
    InSaveFile *openForLoading(const std::string &name) {
        return files.count(name) ? new InSaveFile() : nullptr;
    }
};
struct Screen_EoB {
    void clearPage(int) {}
    void copyPage(int, int) {}
};
struct GUI_EoB {
    std::vector<std::string> offered;
    bool useFinal = true;
    SaveFileManager *saves = nullptr;
    void transferWaitBox() {}
    Common::String transferTargetMenu(Common::Array<Common::String> &targets) {
        for (const auto &target : targets) offered.push_back(target);
        return targets.empty() ? Common::String() : targets[0];
    }
    bool confirmDialogue2(int, int, int) { return useFinal; }
    // The stock list of "<target>.###" slots below 990; picks the first.
    bool transferFileMenu(Common::String &target, Common::String &selection) {
        selection.clear();
        for (const auto &name : saves->files) {
            if (name.size() == target.size() + 4 && !name.compare(0, target.size() + 1, target + ".") &&
                name.compare(target.size() + 1, 3, "990") < 0) {
                selection = name;
                return true;
            }
        }
        return false;
    }
};
struct Flags { Common::Platform platform = Common::kPlatformDOS; };
struct EoBCoreEngine {
    GUI_EoB *_gui;
    SaveFileManager *_saveFileMan;
    Flags _flags;
    int imports = 0;
    void updateInput() {}
    void importOriginalSaveFile(int) { ++imports; }
    void startImport() {
        %(import)s
    }
};
struct TransferPartyWiz {
    EoBCoreEngine *_vm;
    Screen_EoB *_screen;
    bool transferFileDialogue(Common::String &dest);
};
%(transfer)s
%(configure)s

static void launch(const char *game) {
    // --auto-detect's temporary target for the selected game only.
    ConfMan = Common::ConfigManager();
    ConfMan.active = game;
    ConfMan.domains[game]["gameid"] = game;
    ConfMan.domains[game]["id_came_from_command_line"] = "1";
    ConfMan.defaults["importOrigSaves"] = "true";
}

static void unsaved_only(void) {
    for (auto &domain : ConfMan.domains)
        if (!domain.second.count("id_came_from_command_line")) ConfMan.flushes += 1000;
}

extern "C" int imports(const char *game, int configured, int starts) {
    int total = 0;
    for (int i = 0; i < starts; ++i) {
        launch(game);  // a fresh boot: nothing from the last start was saved
        if (configured) configureSaveSharing(game);
        SaveFileManager saves;
        GUI_EoB gui;
        EoBCoreEngine vm{&gui, &saves, {}};
        vm.startImport();
        total += vm.imports;
    }
    return total;
}

// Returns 1 if a transfer source was chosen (written to `dest`), 0 if the
// dialogue had nothing to offer; `offered` gets the EOB I targets listed.
extern "C" int transfer(int configured, const char *files, int use_final, char *dest,
                        char *offered, int *domains) {
    launch("eob2");
    if (configured) configureSaveSharing("eob2");
    SaveFileManager saves;
    for (const char *p = files; *p; p += std::strlen(p) + 1) saves.files.insert(p);
    GUI_EoB gui;
    gui.saves = &saves;
    gui.useFinal = use_final;
    EoBCoreEngine vm{&gui, &saves, {}};
    Screen_EoB screen;
    TransferPartyWiz wiz{&vm, &screen};
    Common::String chosen;
    bool result = wiz.transferFileDialogue(chosen);
    std::strcpy(dest, chosen.c_str());
    offered[0] = 0;
    for (const auto &target : gui.offered) {
        std::strcat(offered, target.c_str());
        std::strcat(offered, " ");
    }
    unsaved_only();
    *domains = (int)ConfMan.domains.size() + ConfMan.flushes;
    return result;
}

extern "C" int existing_eob_target_kept() {
    launch("eob2");
    ConfMan.domains["eob"]["gameid"] = "eob";
    ConfMan.domains["eob"]["path"] = "/kept";
    configureSaveSharing("eob2");
    return ConfMan.domains["eob"]["path"] == "/kept" && !ConfMan.domains["eob"].count("id_came_from_command_line");
}
"""


class SaveSharingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        backend = (ROOT / "main/scummvm_backend.cpp").read_text()
        common = (SCUMMVM / "engines/kyra/engine/eobcommon.cpp").read_text()
        chargen = (SCUMMVM / "engines/kyra/engine/chargen.cpp").read_text()
        source = STUB % {
            "import": extract(common, 'if (ConfMan.getBool("importOrigSaves")) {'),
            "transfer": extract(chargen, "bool TransferPartyWiz::transferFileDialogue("),
            "configure": extract(backend, "static void configureSaveSharing("),
        }
        cls.temp = tempfile.TemporaryDirectory()
        path = Path(cls.temp.name) / "sharing.cpp"
        path.write_text(source)
        library = Path(cls.temp.name) / "sharing.so"
        subprocess.run([shutil.which("c++") or "c++", "-std=c++14", "-Wall", "-Wextra",
                        "-Werror", "-shared", "-fPIC", str(path), "-o", str(library)],
                       check=True)
        cls.lib = ctypes.CDLL(str(library))
        cls.lib.imports.argtypes = [ctypes.c_char_p, ctypes.c_int, ctypes.c_int]
        cls.lib.transfer.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p,
                                     ctypes.c_char_p, ctypes.POINTER(ctypes.c_int)]

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def transfer(self, files, configured=True, use_final=True):
        dest, offered = ctypes.create_string_buffer(64), ctypes.create_string_buffer(256)
        domains = ctypes.c_int()
        chosen = self.lib.transfer(configured, b"".join(f.encode() + b"\0" for f in files) + b"\0",
                                   use_final, dest, offered, ctypes.byref(domains))
        return chosen, dest.value.decode(), offered.value.decode().split(), domains.value

    def test_original_save_import_never_runs(self):
        # Without the backend the prompt returns on every start: the setting
        # it clears belongs to a target that is never saved.
        self.assertEqual(self.lib.imports(b"eob", False, 3), 3)
        for game in (b"eob", b"eob2"):
            self.assertEqual(self.lib.imports(game, True, 3), 0, game)

    def test_eob2_transfer_finds_eob1_saves_in_the_shared_folder(self):
        files = ["eob.003", "eob.999", "eob2.001"]
        # Stock behavior on the handheld: no EOB I target, nothing offered.
        self.assertEqual(self.transfer(files, configured=False)[:3], (0, "", []))
        chosen, dest, offered, domains = self.transfer(files)
        self.assertEqual((chosen, dest, offered), (1, "eob.003", ["eob"]))
        # Two targets, both unsaved: scummvm.ini is not changed.
        self.assertEqual(domains, 2)

    def test_final_eob1_save_is_offered_first(self):
        self.assertEqual(self.transfer(["eob.fin", "eob.003"])[:2], (1, "eob.fin"))
        # Declining the final save falls back to the ordinary slots.
        self.assertEqual(self.transfer(["eob.fin", "eob.003"], use_final=False)[:2],
                         (1, "eob.003"))

    def test_no_eob1_save_leaves_the_choice_empty(self):
        chosen, dest, offered, _ = self.transfer(["eob2.001", "eob.999"])
        self.assertEqual((chosen, dest, offered), (0, "", ["eob"]))

    def test_existing_eob_target_is_not_replaced(self):
        self.assertTrue(self.lib.existing_eob_target_kept())


if __name__ == "__main__":
    unittest.main()
