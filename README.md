<div align="center">

# quilt

**`git switch` for agents that work at the same time.**

Every branch gets the whole repository to itself, at the same path, with the dependencies already installed.<br>
No worktrees to set up. Nothing to configure. Nothing left behind.

[![status: alpha](https://img.shields.io/badge/status-alpha-f47230)](docs/status.md)
[![python 3.11+](https://img.shields.io/badge/python-3.11%2B-257de0)](pyproject.toml)
[![licence: MIT](https://img.shields.io/badge/licence-MIT-00b894)](LICENSE)

<img alt="Terminal recording: a plan file names four holes, git quilt plan runs four agents at once and merges them, git quilt status shows what each is touching, and the tests pass." src="docs/demo.svg" width="860">

[Replays](https://drksci.github.io/quilt/pages/) · [Benchmarks](docs/benchmarks.md) · [How it works](docs/design.md) · [For agents](docs/agents.md) · [Status](docs/status.md)

</div>

## Four agents, one repository

With a worktree each, every agent gets its own copy of everything and they meet at merge time. With quilt, each agent sees the one repository through its own thin layer, their work fills in side by side, and the main line gets the finished change once.

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/views-dark.svg"><img alt="What each agent sees. Four agents fill four holes in one file. With a worktree each: four copies of the dependencies and three conflicting merges. With quilt: one set of dependencies, fills land on the plan, and the plan lands on the main line." src="docs/img/views-light.svg"></picture>

## Measured with real agents

Four Claude Code agents on [flask](https://github.com/pallets/flask) at once, both ways, each told its job in plain words and nothing about quilt.

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/summary-dark.svg"><img alt="Four scenarios with real agents. Disjoint work takes about the same either way. With shared files a worktree per agent takes about twice as long, because agents have to settle merge conflicts. When a signature changes under another agent's code, a worktree per agent leaves the main line failing and quilt does not." src="docs/img/summary-light.svg"></picture>

- **Shared files:** 59 s and three conflicts for agents to settle, against 23 s and none.
- **A signature changing under another agent:** worktrees merge it cleanly and leave the main line failing. quilt sends the affected agent back first.
- **Disjoint work:** about the same, 9 s and 11 s.

Watch any of it, step by step, with what each agent was told and said: [the conflicts](https://drksci.github.io/quilt/pages/#live/fills) · [the collision](https://drksci.github.io/quilt/pages/#live/collision) · [the main line breaking](https://drksci.github.io/quilt/pages/#live/signature)

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/replay-dark.svg"><img alt="Replay of four agents filling four holes. With a worktree each, three merges conflict and an agent settles each one. With quilt, all four merge at once." src="docs/img/replay-light.svg"></picture>

## Use it

```bash
uv tool install git+https://github.com/drksci/quilt
```

```bash
git quilt run fix-login -- claude        # an agent on its own branch
git quilt run add-search -- codex        # another, at the same time, at the same path
git quilt status                         # who is touching what
git quilt merge fix-login                # onto the main line
```

Inside, an agent edits files and uses `git` as it always does. Its work is saved to its branch when it stops.

## Plan a change

Split a change into holes and let agents fill them in parallel. The procedure is fixed, from declaring the holes to the last merge.

```toml
name = "search"                          # the plan's branch
declare = "sh plans/declare-search.sh"   # adds the functions, with stand-in bodies

[[fill]]
branch = "search-index"
holes = ["src/search.py::build_index"]
run = "claude -p 'Fill in build_index in src/search.py. {note}'"

[[fill]]
branch = "search-query"
holes = ["src/search.py::query"]
run = "claude -p 'Fill in query in src/search.py. {note}'"
```

```bash
git quilt plan search.toml
```

Fills land on the plan, and the plan lands on the main line once no hole is open. If an agent finds its signature wrong and changes it, that lands first and the agents that use it are sent back with a note.

## How it works

- **A task is an ordinary branch.** `git log`, `git push` and `gh pr create` work on it.
- **A view is the repository, privately.** A copy-on-write layer over the checkout, seen only by that agent.
- **Nothing is refused while working.** No locks to wait for. The first branch to merge wins.
- **Holes and plugs, not test-first.** A signature is a contract and a body is a hole. A branch that only fills bodies cannot break another, so it merges at once. The repository's check runs only where a signature changed.
- **Changelogs and lockfiles are not conflicts.** Lists merge as sets.
- **It leaves no trace.** No file, hook or setting is added to the repository or to a harness.

[Read the design](docs/design.md)

---

<div align="center">

[Contributing](CONTRIBUTING.md) · [Changelog](CHANGELOG.md) · [MIT](LICENSE)

</div>
