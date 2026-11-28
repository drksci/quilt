<div align="center">

<img src="docs/pages/logo.svg" width="56" alt="">

# quilt

**`git switch` for agents that work at the same time.**

[![status: alpha](https://img.shields.io/badge/status-alpha-f47230)](docs/status.md)
[![python 3.11+](https://img.shields.io/badge/python-3.11%2B-257de0)](pyproject.toml)
[![licence: MIT](https://img.shields.io/badge/licence-MIT-00b894)](LICENSE)

</div>

Agents that work in parallel are usually given a Git worktree each, and they divide the work by file. Files are the wrong unit. Two agents that add a line to the same changelog, or write different functions in the same module, will conflict when their worktrees merge, and someone has to stop and untangle it. quilt divides the work by hole instead. A change is laid out as function signatures with placeholder bodies, each hole is given to one agent, and each agent fills its hole in a thin private layer over the one repository. Filling one hole cannot conflict with filling another, so each agent's work merges as soon as it is finished, and the repository's tests only need to run when a signature changes.

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/demo-dark.svg"><img alt="Two consoles replaying the same job on one clock: four Claude Code agents each fill one function in flask. On the left, quilt runs one plan and all four merge without a conflict. On the right, with a worktree per agent, three of the four merges conflict in the changelog and an agent has to settle each one, so it finishes much later. Under each console a strip shows what every agent was doing." src="docs/img/demo-light.svg" width="100%"></picture>

Both consoles replay one real run: four Claude Code agents, each asked to fill one function in [flask](https://github.com/pallets/flask). [Step through it](https://drksci.github.io/quilt/pages/#live/fills), with every prompt and every agent's report.

## One repository, a thin layer for each agent

With worktrees, every agent has its own copy of every file and its own install of the dependencies. With quilt there is one of each. An agent's view is the repository as it stands, plus a layer that holds only what that agent has changed.

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/topology-dark.svg"><img alt="Two shapes side by side. With a worktree per agent, each of four agents has a full copy of demo_helpers.py, CHANGES.rst, uv.lock and the .venv directory, and three of the four conflict in CHANGES.rst when they merge. With quilt there is one copy of each, every agent is a thin layer holding one function and one changelog line, and all four land." src="docs/img/topology-light.svg" width="100%"></picture>

## A function is a hole

A plan writes each new function down as a signature with a placeholder body. The project still imports and its tests still pass, so everything else can be written against the signatures straight away. Each agent then replaces one placeholder.

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/hole-dark.svg"><img alt="A hole in the code. First the plan declares each function with its signature and a placeholder body; the module still imports and all 494 of flask's tests still pass. Then each agent fills one body in its own view, leaving the signature alone. Then the fills merge as they finish, and the main line receives the module once every hole is filled." src="docs/img/hole-light.svg" width="100%"></picture>

## Bodies merge at once, signatures are checked

quilt reads the syntax of what a branch changed. No other branch can depend on a function's body, so a branch that only changes bodies is merged straight away. A changed signature can break code elsewhere, so the tests run on the merged result first, and any agent whose work was written against the old signature is sent back with a note.

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/merging-dark.svg"><img alt="A branch that changes the body of slugify merges at once. A branch that makes clamp's bounds keyword-only has the tests run on the merged result before the main line moves, and a branch whose test called clamp the old way is sent back and fixes its call." src="docs/img/merging-light.svg" width="100%"></picture>

## The result

The same four agents were run both ways on four jobs, from work that never overlaps to one agent changing a signature while another writes a test against the old one.

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/summary-dark.svg"><img alt="Four scenarios with real agents. Disjoint work takes about the same either way. With shared files a worktree per agent takes about twice as long, because agents have to settle merge conflicts. When a signature changes under another agent's code, a worktree per agent leaves the main line failing and quilt does not." src="docs/img/summary-light.svg" width="100%"></picture>

Replays of each: [four holes and one changelog](https://drksci.github.io/quilt/pages/#live/fills), [two agents on one function](https://drksci.github.io/quilt/pages/#live/collision), [a signature changing under another agent](https://drksci.github.io/quilt/pages/#live/signature). [How it was measured](docs/benchmarks.md).

## Use it

Give your agent this line:

```text
Use quilt for this repository: https://drksci.github.io/quilt/llms.txt
```

It needs nothing installed or configured beforehand. To drive quilt yourself, see [usage](docs/usage.md).

---

<div align="center">

[Replays](https://drksci.github.io/quilt/pages/) · [Usage](docs/usage.md) · [Design](docs/design.md) · [Benchmarks](docs/benchmarks.md) · [Status](docs/status.md) · [Contributing](CONTRIBUTING.md) · [MIT](LICENSE)

</div>
