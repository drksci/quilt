<div align="center">

# quilt

**`git switch` for agents that work at the same time.**

[![status: alpha](https://img.shields.io/badge/status-alpha-f47230)](docs/status.md)
[![python 3.11+](https://img.shields.io/badge/python-3.11%2B-257de0)](pyproject.toml)
[![licence: MIT](https://img.shields.io/badge/licence-MIT-00b894)](LICENSE)

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/topology-dark.svg"><img alt="Two shapes side by side. With a worktree per agent, each of four agents has a full copy of the code and the dependencies, and three of the four conflict when they merge back. With quilt there is one copy of each, every agent sees it through a thin layer holding only its own changes, and all four land." src="docs/img/topology-light.svg" width="860"></picture>

<img alt="Terminal recording: a plan file names four holes, git quilt plan runs four agents at once and merges them, git quilt status shows what each is touching, and the tests pass." src="docs/demo.svg" width="860">

[Replays](https://drksci.github.io/quilt/pages/) · [Benchmarks](docs/benchmarks.md) · [How it works](docs/design.md) · [For agents](docs/agents.md) · [Status](docs/status.md)

</div>

Agents that work in parallel are usually given a Git worktree each, and they divide the work by file. Files are the wrong unit. Two agents that add a line to the same changelog, or write different functions in the same module, will conflict when their worktrees merge, and someone has to stop and untangle it. quilt divides the work by hole instead. A change is laid out as function signatures with placeholder bodies, each hole is given to one agent, and each agent fills its hole in a thin private layer over the one repository. Filling one hole cannot conflict with filling another, so each agent's work merges as soon as it is finished, and the repository's tests only need to run when a signature changes.

## Four agents, one repository

The usual way to run agents in parallel is a Git worktree for each. Every agent then has its own copy of the code and the dependencies, and the copies meet for the first time when they merge. With quilt the agents share one repository. Each sees it through a thin layer that holds only its own changes.

Here is one test of the difference. A new module in [flask](https://github.com/pallets/flask) declares four functions with placeholder bodies. Four Claude Code agents are started at the same moment, one per function, each with a prompt like this and nothing else:

> In src/flask/demo_helpers.py the function slugify is a stub that raises NotImplementedError. Implement it: turn text into a lower-case slug: words joined by single hyphens, surrounding whitespace ignored. Keep its signature exactly as it is. Add a test for it in a new file tests/test_demo_slugify.py and run that file with .venv/bin/python -m pytest. Add one line about it at the top of the unreleased list in CHANGES.rst. Do not change anything else. When you are done, commit your work with git.

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/views-dark.svg"><img alt="What each agent sees. Four agents fill four holes in one file. With a worktree each: four copies of the dependencies and three conflicting merges. With quilt: one set of dependencies, each agent's work lands on the plan, and the plan lands on the main line." src="docs/img/views-light.svg"></picture>

With a worktree each, the four agents finished their functions and then three of the four merges conflicted, because every agent had added its line at the top of the same changelog. An agent was asked to settle each conflict, and the whole run took 59 s. With quilt the same four agents took 23 s and nothing conflicted.

[Replay this run](https://drksci.github.io/quilt/pages/#live/fills), step by step, with every prompt and every agent's report.

## Four scenarios

The same comparison was run on four scenarios, from agents that never overlap to one agent changing a function's signature while another writes a test against the old one.

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/summary-dark.svg"><img alt="Four scenarios with real agents. Disjoint work takes about the same either way. With shared files a worktree per agent takes about twice as long, because agents have to settle merge conflicts. When a signature changes under another agent's code, a worktree per agent leaves the main line failing and quilt does not." src="docs/img/summary-light.svg"></picture>

In the last one the worktree run merged both changes without complaint and left the tests failing. quilt merged the signature change, sent the second agent back to fix its test, and the tests passed. It took longer, 36 s against 14 s, because it did that work.

Replays: [two agents on one function](https://drksci.github.io/quilt/pages/#live/collision), [the signature change](https://drksci.github.io/quilt/pages/#live/signature). [How it was measured](docs/benchmarks.md).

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

The agent edits files and uses `git` the way it normally would. When it stops, quilt commits whatever it left uncommitted to its branch.

## Plan a change

A larger change can be split up front. A plan names the functions to be written and gives each one to an agent. quilt adds the functions with placeholder bodies, runs the agents at the same time, and merges their work.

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

The agents' work is collected on the plan's branch, which is merged into the main line once every function has a real body. If an agent decides its function needs a different signature and changes it, quilt merges that change first and runs the agents that call the function again, with a note describing the change.

## How it works

A task is an ordinary Git branch, so `git log`, `git push` and `gh pr create` work on it. quilt gives the branch a view: the repository's files as that branch has them, laid over the main checkout so that the installed dependencies are shared. Only the processes started in the view can see it.

Agents are never made to wait for each other. They all write freely, and the first branch to merge wins. A branch that conflicts with it is told which files are involved, and its agent settles the conflict with `git merge` in its own view.

quilt reads the syntax of what a branch changed. A branch that only changes function bodies cannot break another branch's code, so it is merged straight away. A branch that changes a function's signature can, so the repository's tests are run on the merged result before the main line moves. Changelogs and similar lists are merged entry by entry and do not conflict.

quilt adds no files, hooks or settings to the repository. [The design page](docs/design.md) explains each part and what was measured to justify it.

---

<div align="center">

[Contributing](CONTRIBUTING.md) · [Changelog](CHANGELOG.md) · [MIT](LICENSE)

</div>
