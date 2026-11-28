# Status

Alpha. Nothing here is released. The loop (work on a branch in a view, save, merge, plan) runs and is tested on Linux; the sections below say what exists, what was measured, what is not verified and what is next.

## Built

- A patch is a piece of a change marked in the source with a `quilt:patch ID` comment. It is tracked by its marker, so renaming or moving its function does not lose it. A branch cannot merge with its own patch still open, a branch that removes another branch's marker is refused, and the main line never carries one. Tested in Python, in one other language and in a file with no grammar. Not tested: a formatter that breaks the marker across lines, and Git older than 2.38.
- `git quilt switch BRANCH` opens a shell on a branch, and `git quilt run BRANCH -- COMMAND` runs a command there. The branch is an ordinary Git branch, made from the main line if new, and checked out only in its view. The main checkout is not switched or written to.
- A view is made on demand under `.git/quilt/views/`. quilt takes the finest kind the machine supports: `overlay` (Linux), `clone` (APFS, Btrfs, XFS) or `copy` (any filesystem). In a clone or a copy, the main checkout's path is rewritten to the view's wherever a copied text file records it. `checkout` (no dependencies) is used only when asked for. `git quilt clean BRANCH` deletes a view and leaves the branch.
- When a command in a view ends, what it wrote and Git does not ignore is committed to the branch. Commits it made itself are kept as they are. `git push` from inside a view works.
- `git quilt merge BRANCH` merges a branch into the branch it was started from (`--from`), or the main line. It uses `git merge-tree`, merges a conflicting list file as the union of both sides, runs the repository's check in a fresh view when a signature changed on either side, moves the target with a compare-and-swap, updates the main checkout's files when the target is the main line, and removes the branch, its view and its locks. A branch with patches still assigned beneath it is refused. `run --merge` merges when the command succeeds.
- `git quilt plan FILE` runs a plan as a fixed procedure: declare the patches on a plan branch, assign them, run every fill at once, merge the fills into the plan branch in order, then merge the plan branch. A fill that changes a signature merges first, and the fills that mention the changed function are run again with a note, for up to three rounds. A fill that fails or leaves its patch unfilled stops the plan. In the plan file the key for the patches is `patches` (IDs), and the older `holes` (`PATH::NAME`) is still accepted. `--log` writes each step as a line of JSON.
- `git quilt status` draws the branches in flight, the files and functions each changes, by kind, the overlaps marked as colliding or as able to stand, the patches and their state, and what a person has locked. `--json` gives the same as data.
- `git quilt lock`, `locks` and `unlock`: a person's lock on a function, file or directory stops any branch that changes it from merging; `--for` assigns files or functions to a branch, all or none, whether or not they exist yet. `git quilt assign` is the same command as `lock`.
- `git quilt init` reports what it found in a repository and writes nothing. `git quilt brief` turns that into a briefing for an agent, different inside a view and outside.
- `git quilt mcp` serves brief, status, add, show, run, lock, merge and survey as tools over the Model Context Protocol on stdio.
- [llms.txt](llms.txt) is what an agent is pointed at. [usage.md](usage.md) is the same for a person.
- `scripts/bench` runs four tasks on flask with a worktree per agent and with quilt, with scripted or real agents (`--agent`, `--model`, `--harness`, `--scenario`). It records every turn of every agent with its tokens and tool calls, stamps the results with the versions of quilt, Git, the agent and the model, and writes them as JSON to `docs/pages/`. The page there draws the summary and the replays from that JSON in the browser. `scripts/demo_split.py` draws the README's two-console recording from that log, and `scripts/demo_topology.py` its still diagrams. Colours come from one palette, `scripts/tokens.py`. `.claude/skills/explain/` holds the rules for pictures and wording. `scripts/bench-setup` compares set-up cost on any repository, and `scripts/measure-view` times each kind of view.
- `git quilt survey`: reads history and reports collisions by file, by function and under a rule per kind of file (code, list, derived, opaque), the shape of each commit, the rate of signature changes, and the most contested files and functions. Tested on Python and Rust sources. Its output still labels commit shapes "interiors only" and "changes an edge", which mean bodies only and a changed signature.
- Function extraction from any language with a tree-sitter grammar, using one rule.

## Measured so far

Collisions. On flask (`49943b5a`) and ripgrep (`3e85c6c`), 500 non-merge commits each, window of 8:

| | flask | ripgrep |
|---|---|---|
| File collisions removed by locks on functions | 8.0% | 7.8% |
| File collisions removed by kind rules | 77.0% | 90.2% |
| Commits blocked by file | 63.8% | 57.2% |
| Commits blocked under kind rules | 29.0% | 10.2% |
| Changed files in which functions were found | 49.5% | 44.3% |

Most contention is on list files (changelog, manifests, workflow files, import blocks) and derived files (lockfiles). The kind-rule figures are upper bounds: the list rule ignores line position, and no generator is run. The README has the full table.

Shape of commits, same histories:

| | flask | ripgrep |
|---|---|---|
| Touch no function, method or class | 52.4% | 55.8% |
| Fill bodies only | 23.8% | 21.8% |
| Add a function new to the tree | 3.6% | 8.4% |
| Change or remove a signature | 20.2% | 14.0% |
| Pairs where the later commit uses a function the earlier one added | 4 of 3,472 | 2 of 3,472 |
| of which no kind rule sees a collision | 1 | 1 |

A function counts as new when its name appears nowhere in the tree before the commit, and as used when a later commit's added lines mention the name. Both are textual. The finding is that writing a signature first and its body later would have mattered in almost no pairs, so that tier is not built. These are maintenance histories, and new work planned as patches may differ.

Survey speed. 500 flask commits on a 4-core 2.1 GHz Xeon, grammars already fetched:

| | Wall time |
|---|---|
| Walking every syntax node from Python | 9.0 s |
| Finding functions with one tree-sitter query | 7.6 s |
| The same, with commit shapes and one `git grep` per added function | 11.9 s |

Of the 7.6 s, 4.3 s is the tree-sitter parse of 1,612 file versions (2.7 ms each) and 1.3 s is the query, both already native code. About 1.5 s is Python. A rewrite in another language could remove that last part only. The parse could be skipped on a repeat run by a cache keyed by blob id, and spread across cores on a first run. Neither is built, because the survey is run rarely and no measurement shows a need.

Start-up. `git quilt --version` takes 65 ms, against 15 ms for an empty Python process. This will matter once a hook runs on every tool call, and has to be measured again then.

Task refs and views. Linux 6.18 on ext4, 4-core 2.1 GHz Xeon, each repository with its dependencies installed, measured by `scripts/measure-view`:

| | flask `49943b5a` | ripgrep `3e85c6c` | vite `7d0c054` |
|---|---|---|---|
| Tracked files | 236 | 231 | 3,023 |
| Checkout with dependencies | 236 MB (`.venv`) | 410 MB (`target`) | 842 MB (`node_modules`) |
| Command | `pytest -q -x` | `cargo build -q --offline` | `pnpm exec eslint --version` |
| Command in the main checkout | 1.35 s | 0.08 s | 0.53 s |
| Write one edit to the task ref (median of 20) | 21 ms | 22 ms | 29 ms |
| Overlay view: make | 0.019 s | 0.019 s | 0.024 s |
| Overlay view: first command | 1.74 s | 0.97 s | 0.47 s |
| Overlay view: second command | 1.47 s | 0.10 s | 0.45 s |
| Overlay view: disk used | under 1 MB | 133 MB | under 1 MB |
| Checkout view: make | not timed | 0.044 s | 0.38 s |
| Checkout view: first command | fails, no `.venv` | 9.5 s (cold build) | 1.75 s (pnpm installs first) |
| Checkout view: disk used | not timed | 403 MB | 829 MB apparent |
| Clone view | not available on ext4 | not available on ext4 | not available on ext4 |

Real agents, both ways. Flask at `49943b5a`, four agents per task, one run each: Claude Code 2.1.332 (Claude Code), model `claude-sonnet-5-5`, quilt 0.1.0 at 678bd22. Each was told its job in plain words and nothing about quilt. Where a merge conflicted or was refused, an agent was asked to settle it. Every turn is recorded with its tokens and tool calls. The [benchmarks page](benchmarks.md) has the method, and the [replays](https://drksci.github.io/quilt/pages/) show every step.

| Task | A worktree per agent | quilt |
|---|---|---|
| Disjoint files | 9 s, 4 agent runs, 12 turns, 413 tokens out, $0.23, 0 conflicting or refused, main line passes | 11 s, 4 agent runs, 15 turns, 469 tokens out, $0.25, 0 conflicting or refused, main line passes |
| Four patches in one file, one changelog | 55 s, 7 agent runs, 30 turns, 2,137 tokens out, $0.53, 3 conflicting or refused, main line passes | 24 s, 4 agent runs, 21 turns, 1,499 tokens out, $0.37, 0 conflicting or refused, main line passes |
| Two agents rewrite one function | 72 s, 7 agent runs, 36 turns, 2,476 tokens out, $0.60, 3 conflicting or refused, main line passes | 39 s, 5 agent runs, 23 turns, 1,348 tokens out, $0.40, 1 conflicting or refused, main line passes |
| A signature changes under another agent's code | 14 s, 4 agent runs, 18 turns, 743 tokens out, $0.29, 0 conflicting or refused, main line FAILS | 34 s, 5 agent runs, 22 turns, 1,067 tokens out, $0.36, 0 conflicting or refused, main line passes |

- All four tasks cost $1.65 with a worktree per agent and $1.39 with quilt.
- In the worktree arm every conflict but one was in the changelog, and an agent took 12 to 23 s to settle each.
- In the last task quilt merged the signature change first and sent the agent whose test used the old signature back with a note. It changed its test, and the main line passed. With worktrees the two merged cleanly and the main line was left failing.
- This is the fifth run of the benchmark. The second, third and fifth gave the same picture within a few seconds per task. The fourth stopped part-way when one of four parallel `git worktree add` calls failed in the worktree arm; the harness now retries that step and writes results as it goes. The first found two faults, both fixed and tested since: the main checkout was not always brought up to its branch after a merge, and an idle view saw files that other branches had merged as its own untracked files.
- One harness and one model, on small tasks.

Scripted agents, both ways. Flask at `49943b5a`, same machine, one run each. These isolate the mechanics from the model.

| Task | A worktree per agent | quilt |
|---|---|---|
| Disjoint files | 3.9 s, 267 MB, 0 conflicting or refused, main line passes | 2.7 s, 1 MB, 0 conflicting or refused, main line passes |
| Four patches in one file, one changelog | 4.2 s, 270 MB, 3 conflicting or refused, main line passes | 4.2 s, 1 MB, 0 conflicting or refused, main line passes |
| Two agents rewrite one function | 4.2 s, 267 MB, 3 conflicting or refused, main line passes | 3.9 s, 1 MB, 1 conflicting or refused, main line passes |
| A signature changes under another agent's code | 4.1 s, 267 MB, 0 conflicting or refused, main line FAILS | 9.4 s, 1 MB, 1 conflicting or refused, main line passes |

- Where quilt is slower: a merge takes 0.2 to 0.4 s against 0.01 s for `git merge`, and in the last task all four merges ran the 494 tests, because a signature had changed on the main line since each branch began.
- The scripted "settle by hand" steps take a fraction of a second. For a person or an agent each is a turn of work, so the count matters and the time does not.
- Set-up for four workspaces with heavier dependencies: ripgrep 33.2 s and 1,616 MB as worktrees, 0.3 s and 1 MB as views; vite 4.5 s and 1,072 MB, against 0.9 s and 1 MB.
- A copied view of flask took 3.0 s and 223 MB to make, and then ran the tests as fast as the main checkout.

Read the view table with these in mind.

- An overlay view is made in about 20 ms whatever the size of the dependencies, because nothing is copied. Flask's 494 tests pass in it. The main checkout was clean after every run.
- Cargo rebuilt ripgrep's own crate on the first command in the overlay view, which is the 133 MB. The task had added one file to the package, and no check was made of whether Cargo would also rebuild with no edit at all.
- The checkout view is the worktree-per-agent baseline: it pays the cold build or the install. pnpm's install is quick here only because its store was already warm and it hard-links from it.
- The overlay is mounted on the main checkout's own path, inside the command's mount namespace. An earlier version mounted it elsewhere, and flask's editable install then imported the main checkout's code and not the task's. A clone view on macOS sits at a different path and is expected to have this fault. That is not measured.
- The view table was measured before saving on the way out existed. Measured again with it: overlay views are made in 0.021 to 0.029 s, and the second command takes 1.63 s (flask), 0.12 s (ripgrep) and 0.49 s (vite).
- "Write one edit to the task ref" is the write the tool server makes for an agent with no shell. Edits made inside a view do not use it.
- Inside the overlay's namespace the command runs as user 0, mapped to the real user. The tests also pass when run as an unprivileged user. Tools that refuse to run as root have not been tried.

Clone views and hard links, measured on one Linux machine (6.18.44, 4 cores, a cloud container as root). No Btrfs or XFS exists on its disks, so each was made as a 3 GB image file on the ext4 root, mounted through a loop device (`mkfs.xfs -m reflink=1`, `mkfs.btrfs`). Flask at `49943b5a` with `uv sync`, 8,493 files in `.venv`, run through `scripts/measure-view` with `pytest -q -x` as the command. "Disk added" is the change in the filesystem's own used space after `sync`, since `du` counts shared blocks twice.

| | XFS (reflink) | Btrfs | ext4 |
|---|---|---|---|
| Checkout with dependencies | 210 MB | 224 MB | 229 MB |
| Overlay: make / disk added | 0.034 to 0.040 s / 6.4 MB | 0.034 to 0.042 s / 6.5 MB | 0.038 s / not read (`du` 6 MB) |
| Clone: make / disk added | 0.78, 0.94 s / 12.8 MB | 0.71, 0.56 s / 25.7 MB | refused, see below |
| Copy: make / disk added | 0.59, 0.77 s / 234 MB | 0.78, 0.85 s / 225 MB | 2.18 s / 233 MB |
| First, second command in a clone | 2.9, 2.4 s and 3.1, 1.8 s | 3.0, 2.2 s and 3.0, 1.9 s | not available |
| First, second command in a copy | 3.3, 1.9 s and 2.9, 1.8 s | 2.8, 1.6 s and 3.5, 1.9 s | 2.8, 1.9 s |

- Two runs on each of XFS and Btrfs. The clone view is a quarter to a fifth of the disk of a copy and not much quicker to make here, because the loop devices sit on a warm page cache. The tree walk alone is 0.28 s (XFS) and 0.31 s (Btrfs) for a clone, against 0.50 s and 0.64 s for a copy. A real disk would widen the gap in time, which has not been measured.
- Flask's 494 tests pass in the clone and in the copy on both filesystems, and the main checkout was clean after each run.
- On XFS and Btrfs, `pytest tests/test_task.py -k view` runs the clone test that skips on ext4, and it passes. The previous `cp --reflink=always` path also passed on both.
- Library against `cp` for the clone of `.venv` (three runs each): on XFS `cp -Rp --reflink=always` took 0.23 to 0.34 s and a Python walk with `reflink-copy` 0.27 to 0.37 s; on 10,141 files of `node_modules` 0.23 to 0.27 s against 0.31 to 0.35 s; on Btrfs 0.23 to 0.29 s against 0.28 to 0.34 s. The walk is 0.04 to 0.12 s slower and shares the same blocks. It is used because it is one path for every platform, and `cp` does not exist on Windows. For the copy tier, `cp -Rp` and the same walk with `shutil.copyfile` were within the noise of each other (1.0 s each on a first run, XFS source).
- The library does not keep modes or times. quilt sets them with `shutil.copystat` after each file and after each directory.

Hard-linking the untracked files instead (not built). Each case below made a fresh view with `.venv` (flask), `node_modules` (a project with eslint, 88 packages) or `target` (a small Cargo project) hard-linked file by file, with recorded paths rewritten by writing a new file and renaming it over the link. The main checkout's files were hashed (content, mode, time) before and after. Linking flask's 8,493 files took 0.32 s.

| Writes into `.venv`, `node_modules` or `target` | Main checkout changed? |
|---|---|
| `pytest` (494 tests), `python -m compileall -f`, importing flask | no (the `.pyc` files are written to a temporary name and renamed) |
| `uv pip install`, `--reinstall`, a downgrade, `uv pip uninstall`, `uv pip install -e .`, `uv sync`, `uv sync --reinstall` | no (uv unlinks and creates files) |
| `pip install` and `pip uninstall` inside the venv | no |
| `npm ci`, `npm rebuild`, `npm test`, `node` | no |
| `npm install` (even with nothing to do), `npm install PKG`, `npm uninstall` | yes, `node_modules/.package-lock.json` |
| `cargo build`, even up to date | yes, four files under `target/debug/.fingerprint/` |
| `echo >> FILE`, Python `open(f, "w")` or `"a"`, Node `fs.writeFileSync` over a file | yes, the file |
| `touch FILE`, `chmod FILE` | yes, the time or mode of the one shared file |
| `sed -i FILE` | no (renames a new file over it) |

The tools that install dependencies mostly replace files, and the tools that keep records about them (npm, Cargo) or any script that edits a file in place write through the link. Nothing short of a kernel layer (the overlay, or a clone) stops that, and a list of directories to leave unlinked would be code for each language, which the project avoids. So no hard-link tier is built: it would be fast to make and could corrupt the main checkout and every other view. `uv` takes the same approach for its cache: its documented `link-mode` default is `clone` on macOS and Linux and `hardlink` on Windows, and its documentation (read at docs.astral.sh) says nothing of in-place edits through a link, so it relies on installed files not being edited.

### Real tasks in four languages

Seven tasks from merged commits in httpx, click, attrs, commander.js, cobra and ripgrep are in `scripts/bench_tasks.py`, and each passes `verify`. The dry run of the three that are not Python passed under both tools with no conflict and no refused merge. [Benchmarks](benchmarks.md#tasks-from-other-projects-history) has the figures. Two things were seen and not acted on: on Go, a local variable declaration is listed as a unit of its own, and a branch that changed only documentation had the check run because the main line's signatures had changed since it began.

### A view's size, two ways of reading it

The view table above reads the filesystem's used space before and after, which gives about 6.4 MB for an overlay view on flask. `du` on the same kind of view, after flask's 494 tests ran in it, gives 76 KB: one `.pytest_cache` and the view's records. The benchmark reports `du`, rounded up to 1 MB, for both tools. What the other 6 MB is has not been traced.

## Limits

What is not built, what has not been verified, and where the survey is unreliable.

### Not verified

- The `clone` view has run only on Linux: XFS and Btrfs images on loop devices in one cloud container (see Measured), and its test skips on ext4. It has not run on APFS on macOS, nor on ReFS on Windows. The library's own documentation says its Windows implementation "is currently untested and probably buggy". On a Mac, run `scripts/measure-view /path/to/repo` and `uv run pytest -q tests/test_task.py -k view -rs` (the clone case must pass and not skip).
- Native Windows. `git quilt` starts commands with `sh` and takes file locks with `fcntl`, so it refuses to run there and says to use WSL 2. Nothing for native Windows has been run, and no ReFS or Dev Drive was available.
- WSL 2. The Microsoft kernel configuration for the 6.6 and 6.18 branches sets `CONFIG_USER_NS=y` and `CONFIG_OVERLAY_FS=y`, so the overlay view should work as on Linux. That is read from the source, not run. The Microsoft documentation advises keeping files in the Linux filesystem and not under `/mnt/c` for speed. quilt prints that advice when the checkout is under `/mnt` in WSL and the view falls to a copy. On a Windows machine, from a repository in the Linux home directory, run `scripts/measure-view ~/repo` and check that the overlay row is present.
- The clone view is made one file at a time. Only 10,141 files (`node_modules`) were measured, and not the 100,000 that some trees hold.
- Path rewriting beyond one case, an editable Python install in flask's virtual environment.
- Any harness other than Claude Code, and any model other than Sonnet.
- What an overlay view with a command running sees when a merge updates the main checkout's files beneath it. The kernel documentation calls this undefined. An idle view is put right on its next use, which is tested.
- `gh` inside a view. `git push` to a local remote was tested, and `gh` was not run.
- `status` on a repository with more than about 3,000 tracked files (views were measured on vite, which has 3,023), and views and `status` with many old branches.
- Two commands at once in one branch's view. An overlay's written layer cannot be shared by two mounts.
- Submodules, sparse checkouts, branch names containing a slash, and a main checkout with uncommitted changes.
- Locks under real concurrency. Creating a ref is atomic; the check for a covering lock is a read before the write.
- The tool server against a real harness. It has answered hand-written requests only.
- The `uvx --from git+https://…` command against the published repository. The same command against a local path was run and took 1.4 s.
- Whether an agent given only that page uses quilt correctly.
- The site as GitHub Pages serves it. Pages is switched on for `main` and `/docs`; the replay page and the docs were opened from a local server and a local Jekyll build, not from the live site.

### Not built

- Regenerating a derived file at merge. A lockfile that conflicts is reported as a conflict.
- Merging the loose text of a code file (an import block) as a set. Only whole list files are.
- Saving at intervals during a long session. Work is saved when the command ends.
- A check that a branch filling a patch changed only what was assigned to it.
- Resuming a plan part-way, and adding or dropping patches while a plan runs.
- A way for a planning loop to wait for a merge or a released lock without polling.
- Replay and live-run benchmarks.
- Anything for more than one repository.

### Known gaps in the survey

- A commit's shape is read from syntax. A body that changes behaviour others rely on counts as filling a body.
- The list rule compares sets of lines. Two entries added at the same position commute in the survey, and a real merge has to order them.
- Derived files are recognised by the `linguist-generated` attribute, a generator's notice in the first five lines, or a lockfile name. Others (`go.sum`, an unmarked `package.json` companion) are read as lists. A hand-written file whose opening lines say "do not edit" is read as derived.
- The one rule finds functions in some markup. reStructuredText directives have a name and a body, so a changelog can count as having units.
- Neighbouring commits by one author count as collisions.
- Renames are read as a removal and an addition.

## Open decisions for the owner

- The licence, currently MIT.
- The name. `quilt` is also the name of a long-standing patch-management tool, which a `git quilt` command invites confusion with. `polycode` was suggested. Whether that or another name is free on GitHub and PyPI has not been checked. A rename touches the repository, the package, the command and every address in the docs, so it is better done once, on its own.

## Next

1. **next** Run `scripts/measure-view` and the tests on macOS, so that the clone view has run and has a measurement.
2. Widen the benchmark: more agents than Claude Code, methods layered on the agent, other ways of sharing a repository as arms, and a prompt of the user's own on a repository of their own. The agent and the method are tables of adapters with one entry each so far.
3. Find out what a live overlay view sees when the main checkout changes beneath it, and decide how the main checkout follows a merge.
4. Replay harness: real commits through views and `merge` in shuffled orders. It measures where Git's merge refuses changes to different functions, which decides whether a finer merge is needed.
5. Regenerate derived files at merge, lockfiles first.
6. Live-run harness and the first task, comparing serial, a worktree per agent, an uncoordinated shared tree, and quilt.
7. Have an agent write the patches (the signatures, the examples and the working stand-ins) and have quilt verify them before the work fans out. Today a person or an agent writes them, and quilt checks only that each assigned patch has its marker.
8. Build the graph of changes (signatures, bodies, list entries and files as nodes, "uses" as edges) as one explicit module. The rules apply it implicitly today, through the unit finder, the kind rules and the merge.
9. A port for each view, so that agents running servers in their views do not clash. A view has its own files and no network of its own.
