# Status

Alpha. Nothing here is released. The loop (work on a branch in a view, save, merge, plan) runs and is tested on Linux; the sections below say what exists, what was measured, what is not verified and what is next.

## Built

- `git quilt switch BRANCH` opens a shell on a branch, and `git quilt run BRANCH -- COMMAND` runs a command there. The branch is an ordinary Git branch, made from the main line if new, and checked out only in its view. The main checkout is not switched or written to.
- A view is made on demand under `.git/quilt/views/`. quilt takes the finest kind the machine supports: `overlay` (Linux), `clone` (APFS, Btrfs, XFS) or `copy` (any filesystem). In a clone or a copy, the main checkout's path is rewritten to the view's wherever a copied text file records it. `checkout` (no dependencies) is used only when asked for. `git quilt clean BRANCH` deletes a view and leaves the branch.
- When a command in a view ends, what it wrote and Git does not ignore is committed to the branch. Commits it made itself are kept as they are. `git push` from inside a view works.
- `git quilt merge BRANCH` merges a branch into the branch it was started from (`--from`), or the main line. It uses `git merge-tree`, merges a conflicting list file as the union of both sides, runs the repository's check in a fresh view when a signature changed on either side, moves the target with a compare-and-swap, updates the main checkout's files when the target is the main line, and removes the branch, its view and its locks. A branch with stubs still assigned beneath it is refused. `run --merge` merges when the command succeeds.
- `git quilt plan FILE` runs a plan as a fixed procedure: declare the stubs on a plan branch, assign them, run every fill at once, merge the fills into the plan branch in order, then merge the plan branch. A fill that changes a signature merges first, and the fills that mention the changed function are run again with a note, for up to three rounds. A fill that fails or leaves its stub unfilled stops the plan. In the plan file the key for the stubs is still `holes`. `--log` writes each step as a line of JSON.
- `git quilt status` draws the branches in flight, the files and functions each changes, by kind, the overlaps marked as colliding or as able to stand, the stubs and their state, and what a person has locked. `--json` gives the same as data.
- `git quilt lock`, `locks` and `unlock`: a person's lock on a function, file or directory stops any branch that changes it from merging; `--for` assigns files or functions to a branch, all or none, whether or not they exist yet. `git quilt assign` is the same command as `lock`.
- `git quilt init` reports what it found in a repository and writes nothing. `git quilt brief` turns that into a briefing for an agent, different inside a view and outside.
- `git quilt mcp` serves brief, status, add, show, run, lock, merge and survey as tools over the Model Context Protocol on stdio.
- [llms.txt](llms.txt) is what an agent is pointed at. [usage.md](usage.md) is the same for a person.
- `scripts/bench` runs four tasks on flask with a worktree per agent and with quilt, with scripted or real agents (`--agent`, `--model`, `--harness`, `--scenario`). It records every turn of every agent with its tokens and tool calls, stamps the results with the versions of quilt, Git, the agent and the model, and writes them as JSON to `docs/pages/`. The page there draws the summary and the replays from that JSON in the browser. `scripts/demo_split.py` draws the README's two-console recording from that log, and `scripts/demo_topology.py` its three diagrams. Colours come from one palette, `scripts/tokens.py`. `.claude/skills/explain/` holds the rules for pictures and wording. `scripts/bench-setup` compares set-up cost on any repository, and `scripts/measure-view` times each kind of view.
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

A function counts as new when its name appears nowhere in the tree before the commit, and as used when a later commit's added lines mention the name. Both are textual. The finding is that writing a signature first and its body later would have mattered in almost no pairs, so that tier is not built. These are maintenance histories, and new work planned as stubs may differ.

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
| Four stubs in one file, one changelog | 55 s, 7 agent runs, 30 turns, 2,137 tokens out, $0.53, 3 conflicting or refused, main line passes | 24 s, 4 agent runs, 21 turns, 1,499 tokens out, $0.37, 0 conflicting or refused, main line passes |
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
| Four stubs in one file, one changelog | 4.2 s, 270 MB, 3 conflicting or refused, main line passes | 4.2 s, 1 MB, 0 conflicting or refused, main line passes |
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

## Limits

What is not built, what has not been verified, and where the survey is unreliable.

### Not verified

- The `clone` view has never run. Its test skips on ext4, and no Mac was available. The `copy` view, which shares its code apart from the copy command, runs and is tested. Run `scripts/measure-view` on macOS to exercise the clone.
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
- A check that a branch filling a stub changed only what was assigned to it.
- Resuming a plan part-way, and adding or dropping stubs while a plan runs.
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
5. Regenerate derived files at merge.
6. Live-run harness and the first task, comparing serial, a worktree per agent, an uncoordinated shared tree, and quilt.
