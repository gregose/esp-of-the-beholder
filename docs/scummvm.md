# ScummVM source, build and update workflow

The checkout vendors ScummVM `v2026.4.0` at
`7d2709da5136866589f7602f5f5a7b17de03420e` in
`third_party/scummvm`. The lock also records pristine upstream tree
`15648d3f185ec67c551fde20ad4223ab47bd2bd7`. The #26 source checkpoint
imports that tree as a squashed subtree and replays the three former patches as
separate `scummvm:` commits. An independently patched pristine copy produced
the same post-patch tree, `76556d15c3bdea5526f2b56773d9a3dae236ae45`.
Source equivalence alone does not establish a firmware build or hardware acceptance.
Use [the build guide](build.md) for the developer loop.

## Navigating and changing source

Inspect
`third_party/scummvm/engines/kyra/gui/gui_eob.cpp` for EOB GUI code; search
within that tree for related engine symbols. Prefer changes in the project
backend or hooks under `main/` where possible. If vendor changes are needed,
edit those files directly; do not export patches or reapply a patch series.

Make each logical downstream change a separate `scummvm:` commit with its
rationale. Keep imports and updates separate from functional changes; separate
engine and `main/` backend changes when practical. Keep the upstream pin
unchanged unless a dedicated update is authorized.

Maintain a prominent dated downstream-modifications record outside the
vendor tree, linked from the top-level README and third-party notices. For
each modification list the date, affected paths and reason; update it with
every new or revised change. Preserve upstream `COPYING`, `COPYRIGHT`,
`AUTHORS`, `LICENSES/`, per-file notices and bundled-component terms; add
individual notices where applicable terms require them. Do not rely on Git
history alone. Before distributing firmware, link the exact corresponding
source and build/install scripts and review applicable GPLv3 section 6 and
Installation Information obligations; this is a technical checklist, not a
legal determination. Never include user game files.

## Auditing downstream changes

The lock records the vendor prefix and pristine upstream tree ID alongside the
repository, tag and commit. Use that current tree ID, not the original import
tag or a tree containing downstream modifications. For example:

```sh
UPSTREAM_TREE="$(python3 -c 'import json; print(json.load(open("config/toolchain.lock.json"))["scummvm"]["pristine_tree"])')"
env -u GIT_EXEC_PATH PATH="/opt/homebrew/bin:$PATH" /opt/homebrew/bin/git diff "$UPSTREAM_TREE" HEAD:third_party/scummvm
env -u GIT_EXEC_PATH PATH="/opt/homebrew/bin:$PATH" /opt/homebrew/bin/git log --oneline --grep='^scummvm:' -- third_party/scummvm
env -u GIT_EXEC_PATH PATH="/opt/homebrew/bin:$PATH" /opt/homebrew/bin/git diff -- third_party/scummvm
env -u GIT_EXEC_PATH PATH="/opt/homebrew/bin:$PATH" /opt/homebrew/bin/git diff --cached -- third_party/scummvm
```

The first diff is committed downstream content; the last two separately
show unstaged and staged changes. A full clone preserving subtree ancestry
should retain the pristine tree. Shallow clones may lack history or objects;
fetch the required history or verified upstream tag before auditing. Do not
assume the upstream commit object itself exists in every downstream clone.

## Imports, updates and validation

Only dedicated import/update PRs should run `git subtree`. Fetch the selected
upstream tag, verify its peeled commit and tree against the proposed lock, and
use that verified commit for the `--squash` import or update. Keep the generated
squash commits, merge parents and `git-subtree-*` trailers. Use **Create a
merge commit** for these PRs, not squash/rebase merging or a rebase across the
subtree operation; Greg reviews and merges. Update conflicts require deliberate
resolution and a fresh audit against the new pristine tree.

Git operations run on the host. This Mac has Homebrew Git 2.56.1 at
`/opt/homebrew/bin/git`; its subtree help was verified with:

```sh
env -u GIT_EXEC_PATH PATH="/opt/homebrew/bin:$PATH" /opt/homebrew/bin/git subtree -h
```

Use the same command-local prefix for subtree imports and updates; clearing
an inherited `GIT_EXEC_PATH` selects Homebrew's helpers, and the temporary
`PATH` ensures subtree's nested Git calls use Homebrew Git too. This does not
change Copilot's bundled Git, app settings, global `PATH`, shell profiles,
system Git, or global Git configuration. No temporary subtree script is needed.
On another macOS host, locate an existing Homebrew with `command -v brew`,
then use `brew --prefix git` to find its Git installation and substitute its
`bin` directory in both command-local paths above. Verify its Git version and
subtree help before use. If Homebrew Git or subtree is missing, stop and
report the dependency; do not silently install or substitute another Git.

For an authorized update, set `NEW_TAG`, `NEW_COMMIT` and `NEW_TREE` to the
independently reviewed upstream tag, peeled commit and pristine tree. From the
host, recover the current pinned split object if a fresh clone lacks it, then
fetch and verify the proposed ref before merging that exact commit:

```sh
set -eu
UPSTREAM_URL="$(python3 -c 'import json; print(json.load(open("config/toolchain.lock.json"))["scummvm"]["repository"])')"
OLD_TAG="$(python3 -c 'import json; print(json.load(open("config/toolchain.lock.json"))["scummvm"]["tag"])')"
OLD_COMMIT="$(python3 -c 'import json; print(json.load(open("config/toolchain.lock.json"))["scummvm"]["commit"])')"
OLD_TREE="$(python3 -c 'import json; print(json.load(open("config/toolchain.lock.json"))["scummvm"]["pristine_tree"])')"
if ! git cat-file -e "$OLD_COMMIT^{commit}" 2>/dev/null; then
  env -u GIT_EXEC_PATH PATH="/opt/homebrew/bin:$PATH" /opt/homebrew/bin/git fetch \
    --no-tags --depth=1 "$UPSTREAM_URL" "refs/tags/$OLD_TAG"
  test "$(git rev-parse 'FETCH_HEAD^{commit}')" = "$OLD_COMMIT"
fi
test "$(git rev-parse "$OLD_COMMIT^{tree}")" = "$OLD_TREE"
env -u GIT_EXEC_PATH PATH="/opt/homebrew/bin:$PATH" /opt/homebrew/bin/git fetch \
  --no-tags "$UPSTREAM_URL" "refs/tags/$NEW_TAG"
test "$(git rev-parse 'FETCH_HEAD^{commit}')" = "$NEW_COMMIT"
test "$(git rev-parse 'FETCH_HEAD^{tree}')" = "$NEW_TREE"
env -u GIT_EXEC_PATH PATH="/opt/homebrew/bin:$PATH" /opt/homebrew/bin/git subtree merge \
  --prefix=third_party/scummvm --squash "$NEW_COMMIT" -m "scummvm: update vendored ScummVM"
```

Stop on a conflict, inspect and resolve it deliberately, and commit the merge
without discarding its squash parent. Update the lock's tag, commit and pristine
tree together, then audit the committed downstream delta against `NEW_TREE`
and inspect staged and unstaged vendor edits separately.

On 2026-11-24, a fresh full-history, single-branch `--no-local` clone of
`a179677` retained the pristine tree and subtree trailers but lacked the
upstream commit object. Fetching only the pinned tag recovered the expected
commit and tree. In that disposable clone, a synthetic upstream child and a
downstream fixture caused an add/add conflict in `git subtree merge --squash`;
the conflict was resolved preserving both fixture changes. The resulting squash
parent retained the expected trailers, and a diff against the synthetic current
pristine tree exposed the existing downstream changes. The real vendor tree
and product pin were unchanged. This rehearsed a synthetic conflict, not an
actual release update; a fresh clone of the eventual merged history remains to
be verified.

The ESP32 component configures and compiles ScummVM out of source under
`build/scummvm-build/build`. The firmware manifest hashes the actual source
tree and records dirty vendor paths supplied from the host because SBX has no
worktree Git metadata. Normal builds do not fetch upstream ScummVM. Verified
in the pinned SBX on 2026-11-24 at `01a00e2`: clean subtree builds in the
worktree and in a fresh `--no-local` project clone (no separate ScummVM
checkout) left `third_party/scummvm` with no modified, untracked, or ignored
files and recorded the same clean vendor hash; a temporary vendor-source edit
was compiled and recorded as dirty by path. The ScummVM ExternalProject does not
rebuild on an incremental `idf.py build` after vendor edits; use
`tools/build.sh`, which rebuilds from clean. See [the build guide](build.md).

The subtree app at `a179677` booted EOB1 on the Sunton and responded to
injected turn and forward inputs before #27 was merged into this branch. The
combined firmware, physical-panel stability and sustained gameplay remain
unverified on the device; see [the build guide](build.md) for the image
identity, preservation checks and evidence limits.
