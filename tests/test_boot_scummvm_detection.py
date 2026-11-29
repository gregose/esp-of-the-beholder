# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the vendored detector's selected-game filter with fake game lists."""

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
#include <string>
#include <vector>

namespace Common {
using String = std::string;
struct FSNode;
using FSList = std::vector<FSNode>;
struct FSNode {
    std::string path;
    enum { kListDirectoriesOnly };
    void getChildren(FSList &children, int) const {
        if (path == "root") children.push_back({"child"});
    }
};
}

struct DetectedGame { std::string engineId, gameId; };
using DetectedGames = std::vector<DetectedGame>;
static DetectedGames getGameList(const Common::FSNode &dir) {
    if (dir.path == "root") return {{"kyra", "eob"}, {"kyra", "eob2"}};
    return {{"kyra", "eob2"}, {"other", "eob2"}};
}

%(rec_list_games)s

int main() {
    const Common::FSNode root{"root"};
    auto eob2 = recListGames(root, "kyra", "eob2", false);
    assert(eob2.size() == 1 && eob2[0].engineId == "kyra" && eob2[0].gameId == "eob2");
    auto eob1 = recListGames(root, "kyra", "eob", false);
    assert(eob1.size() == 1 && eob1[0].gameId == "eob");
    assert(recListGames(root, "kyra", "missing", false).empty());
    auto recursive = recListGames(root, "kyra", "eob2", true);
    assert(recursive.size() == 2);
    assert(recListGames(root, "", "", true).size() == 4);
}
"""


class BootScummvmDetectionTests(unittest.TestCase):
    def test_selected_id_filters_root_and_nested_matches(self):
        source = (ROOT / "third_party/scummvm/base/commandLine.cpp").read_text()
        function = extract(source, "static DetectedGames recListGames(")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            (path / "detect.cpp").write_text(HARNESS % {"rec_list_games": function})
            subprocess.run([shutil.which("c++") or "c++", "-std=c++11", "-DESP_PLATFORM",
                            "-Wall", "-Wextra", "-Werror", str(path / "detect.cpp"),
                            "-o", str(path / "detect")], check=True)
            subprocess.run([str(path / "detect")], check=True)


if __name__ == "__main__":
    unittest.main()
