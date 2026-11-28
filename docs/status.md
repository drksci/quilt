# Status

Pre-alpha. Nothing here is released.

## Built

- `git quilt survey`: reads history and reports collisions by file, by unit and under a rule per kind of shared surface (code, list, derived, opaque), the edge-change rate, and the most contested surfaces. Tested on Python and Rust sources.
- Unit extraction from any language with a tree-sitter grammar, using one rule.

## Prototype

Built to measure the riskiest part of the design. These commands work and are tested, and they have no claims, no land and no hooks around them.

- `git quilt write TASK PATH` commits a file's content to `refs/quilt/tasks/TASK` with plumbing. The checkout, its index and HEAD are untouched. `git quilt read TASK PATH` prints a file as the task sees it: its own branch over HEAD.
- `git quilt run TASK -- COMMAND` runs a command in a view of the task, made on demand and kept under `.git/quilt/views/`. With no command it opens a shell there. `git quilt drop-view TASK` deletes the view and leaves the ref.
- Three kinds of view, finest first: `overlay` (Linux), `clone` (APFS, Btrfs, XFS) and `checkout` (anywhere, without dependencies).
- `scripts/measure-view REPO [COMMAND]` times all of it on a repository.
- `git quilt status` draws the tasks in flight, the surfaces each touches by kind, and the overlaps between tasks, marked as colliding or as able to stand. `--json` gives the same as data.
- `git quilt init` reports what it found in a repository (view tier, shared dependency directories, rule files, check commands) and writes nothing.
- `git quilt mcp` serves status, init, read, write, run and survey as tools over the Model Context Protocol on stdio.
- [agents.md](agents.md) is a page an agent can be pointed at with one sentence.

Not verified:

- The `clone` view has never run. The test for it skips on ext4, and no Mac was available. Run `scripts/measure-view` on macOS to exercise it.
- Views on a repository with more than about 3,000 tracked files.
- Two commands at once in one task's view. An overlay's written layer cannot be shared by two mounts.
- Submodules, sparse checkouts and a main checkout with uncommitted changes.
- The tool server against a real harness. It has answered hand-written requests only.
- The address in [agents.md](agents.md) and the `uvx --from git+https://…` command, which work only once this is on the main branch. The same command against a local path was run and took 1.4 s.
- Whether an agent given only that page uses quilt correctly.
- `init` finds check commands only as executable `check` or `test` scripts, Makefile targets, and backticked commands in `AGENTS.md`, `CLAUDE.md` and `CONTRIBUTING.md`. It found none in flask.

## Not built

- `claim`, the splice, `land`.
- Agent harness hooks.
- Carrying files a command changes in a view (a formatter, a regenerated lockfile) back to the task's ref.
- Replay and live-run benchmarks.

## Measured so far

Collisions. On flask (`49943b5a`) and ripgrep (`3e85c6c`), 500 non-merge commits each, window of 8:

| | flask | ripgrep |
|---|---|---|
| File collisions removed by unit claims | 8.0% | 7.8% |
| File collisions removed by kind rules | 77.0% | 90.2% |
| Commits blocked by file | 63.8% | 57.2% |
| Commits blocked under kind rules | 29.0% | 10.2% |
| Changed files split into units | 49.5% | 44.3% |

Most contention is on list surfaces (changelog, manifests, workflow files, import blocks) and derived files (lockfiles). The kind-rule figures are upper bounds: the list rule ignores line position, and no generator is run. The README has the full table.

Survey speed. 500 flask commits on a 4-core 2.1 GHz Xeon, grammars already fetched:

| | Wall time |
|---|---|
| Walking every syntax node from Python | 9.0 s |
| Finding units with one tree-sitter query | 7.6 s |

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

Read with these in mind.

- An overlay view is made in about 20 ms whatever the size of the dependencies, because nothing is copied. Flask's 494 tests pass in it. The main checkout was clean after every run.
- Cargo rebuilt ripgrep's own crate on the first command in the overlay view, which is the 133 MB. The task had added one file to the package, and no check was made of whether Cargo would also rebuild with no edit at all.
- The checkout view is the worktree-per-agent baseline: it pays the cold build or the install. pnpm's install is quick here only because its store was already warm and it hard-links from it.
- The overlay is mounted on the main checkout's own path, inside the command's mount namespace. An earlier version mounted it elsewhere, and flask's editable install then imported the main checkout's code and not the task's. A clone view on macOS sits at a different path and is expected to have this fault. That is not measured.
- A write is five Git processes. It reads the whole tree into a private index, so its cost should grow with the number of tracked files. The 3,023-file repository is the largest tried.
- Inside the overlay's namespace the command runs as user 0, mapped to the real user. The tests also pass when run as an unprivileged user. Tools that refuse to run as root have not been tried.

## Known gaps in survey

- The list rule compares sets of lines. Two entries added at the same position commute in the survey, and a real merge has to order them.
- Derived files are recognised by the `linguist-generated` attribute, a generator's notice in the first five lines, or a lockfile name. Others (`go.sum`, an unmarked `package.json` companion) are read as lists. A hand-written file whose opening lines say "do not edit" is read as derived.
- The one rule finds units in some markup. reStructuredText directives have a name and a body, so a changelog can count as split into units.
- Neighbouring commits by one author count as collisions.
- Renames are read as a removal and an addition.

## Roadmap

1. **next** Run `scripts/measure-view` on macOS, so that the clone view has a measurement and the absolute-path fault is confirmed or ruled out there.
2. Splice: lift a unit from a task branch onto another head. Property-tested against real history.
3. `claim`, on top of the task refs.
4. `land` with a check in a view.
5. Hooks for one harness.
6. Replay harness.
7. Live-run harness and the first scenario.
