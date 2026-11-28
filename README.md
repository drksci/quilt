# quilt

**`git switch` for agents that work at the same time.** Every branch gets the whole repository to itself, at the same path, with the dependencies already installed. No worktrees to set up, nothing to configure, nothing left behind.

```bash
git quilt run fix-login -- claude        # an agent on its own branch
git quilt run add-search -- codex        # another, at the same time, at the same path
git quilt status                         # who is touching what
git quilt merge fix-login                # onto the main line
```

Inside, an agent edits files and uses `git` as it always does. Its work is saved to its branch when it stops.

> Pre-alpha. It runs and is tested on Linux. macOS and other filesystems use a slower path that is written but not yet run on a Mac. It has been run once with real agents: four Claude Code agents filled four holes in flask in parallel and merged cleanly in 20 s, and in a second run a fill was sent back after another changed a signature it used. Other harnesses are untried. [Status](docs/status.md)

## Against a worktree per agent

Four agents on flask, at once. Both ways run the same scripted edits and the same 494 tests.

**What each agent sees.** With a worktree each, every agent has its own copy of everything. With quilt, each sees the one repository through its own thin layer, the plan's holes fill in side by side, and the main line gets the finished change once.

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/benchmarks/img/fills-views-dark.svg"><img alt="What each agent sees. Four agents fill four holes in one file. With a worktree each: four copies of the dependencies and three conflicting merges. With quilt: one set of dependencies, fills land on the plan, and the plan lands on the main line." src="docs/benchmarks/img/fills-views-light.svg"></picture>

**The same run, step by step,** replayed at real speed:

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/benchmarks/img/fills-dark.svg"><img alt="Replay: four agents fill four functions in one file and add to one changelog. With a worktree each, three of four merges conflict. With quilt, none do." src="docs/benchmarks/img/fills-light.svg"></picture>

**Four scenarios, from no overlap to a broken signature:**

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/benchmarks/img/summary-dark.svg"><img alt="Summary of four scenarios: time, disk, conflicting merges and whether the main line passes, for a worktree per agent and for quilt." src="docs/benchmarks/img/summary-light.svg"></picture>

quilt is slower in the last one (9.4 s against 4.1 s), because it runs the tests where a signature changed, and that is what keeps the main line passing. With heavier dependencies the gap is in set-up: four workspaces for ripgrep take 33 s and 1.6 GB as worktrees, and 0.3 s and 1 MB as views.

The agents in these scenarios are scripts, so this measures the mechanics around an agent and nothing about a model.

- [Method, every scenario and every step](docs/benchmarks.md)
- [Interactive replay](https://drksci.github.io/quilt/pages/), where a moment can be linked, such as [the main line breaking](https://drksci.github.io/quilt/pages/#signature/4.2). It is live once GitHub Pages serves `/docs` from `main`.
- Reproduce it with `scripts/bench`.

## How it works

- **A task is an ordinary branch.** `git log`, `git push` and `gh pr create` work on it. Git itself keeps it from being checked out twice.
- **A view is the repository, privately.** On Linux it is an overlay mount over the checkout, made in 20 ms and seen only by that agent's processes. Elsewhere it is a copy-on-write clone or a plain copy, with recorded paths rewritten. quilt picks; the commands are the same.
- **Nothing is refused while working.** There are no locks to wait for. The first branch to merge wins, and one that truly conflicts settles it with `git merge` in its own view.
- **Holes and plugs, not test-first.** A signature is a contract and a body is a hole. A branch that only fills bodies cannot break another branch, so it merges at once. The repository's check runs only where a signature changed, on either side.
- **Changelogs and lockfiles are not conflicts.** In two real histories, 77% and 90% of file-level collisions go away once lists merge as sets and generated files are regenerated.

[Design](docs/design.md)

## Plan a change

Split a change into holes, and let agents fill them in parallel. The procedure is fixed, from declaring the holes to the last merge, and every step is logged.

```toml
name = "search"                          # the plan's branch
declare = "sh plans/declare-search.sh"   # adds the functions, with stand-in bodies
check = "pytest -q"

[[fill]]
branch = "search-index"
holes = ["src/search.py::build_index"]
run = "claude -p 'Fill in build_index in src/search.py'"

[[fill]]
branch = "search-query"
holes = ["src/search.py::query"]
run = "claude -p 'Fill in query in src/search.py'"
```

```bash
git quilt plan search.toml
```

Fills merge into the plan's branch, and the plan merges into the main line when no hole is left open. The main line never carries a stand-in. If a fill finds its signature wrong and changes it, that lands first and the fills that use it are sent back with a note.

## Install

```bash
uv tool install git+https://github.com/drksci/quilt
```

Or run it without installing, with `uvx --from git+https://github.com/drksci/quilt git-quilt` in place of `git quilt`. It needs Git and [uv](https://docs.astral.sh/uv/).

To hand it to an agent, say: *Use quilt for parallel development: https://github.com/drksci/quilt/blob/main/docs/agents.md*

| Command | |
|---|---|
| `git quilt switch BRANCH` | a shell on a branch, made if new |
| `git quilt run BRANCH -- COMMAND` | a command or an agent there; `--merge` to merge when it succeeds |
| `git quilt status` | branches in flight, overlaps, holes |
| `git quilt merge BRANCH` | merge into the branch it started from |
| `git quilt plan FILE` | declare, fill in parallel, merge |
| `git quilt lock PATH` | keep every branch out of a file or directory, such as the tests |
| `git quilt survey` | how a repository's own history collides |
| `git quilt brief`, `init`, `mcp` | a briefing for an agent; what was found; the same as tools |

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Run `scripts/check` before pushing.

## Licence

MIT. See [LICENSE](LICENSE).
