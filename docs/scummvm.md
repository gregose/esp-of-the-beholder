# ScummVM source, build and update workflow

The checkout vendors ScummVM `v2026.4.0` at
`7d2709da5136866589f7602f5f5a7b17de03420e` in
`third_party/scummvm`. The lock also records pristine upstream tree
`15648d3f185ec67c551fde20ad4223ab47bd2bd7`. The #26 source checkpoint
imports that tree as a squashed subtree and replays the three former patches as
separate `scummvm:` commits. An independently patched pristine copy produced
the same post-patch tree, `76556d15c3bdea5526f2b56773d9a3dae236ae45`.
This verifies source equivalence, not the migrated firmware build or hardware.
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
resolution and a fresh audit against the new pristine tree. A fresh-clone
update rehearsal, including missing-object recovery, remains to be verified.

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

On-device EOB1 boot and playable gameplay remain pending hardware for the
migration; earlier hardware evidence belongs to earlier images and is not
proof for a new build.
