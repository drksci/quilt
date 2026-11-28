<div align="center">

<img src="docs/pages/logo.svg" width="56" alt="">

# quilt

**Git subcommands that let several coding agents work on one repository at once, without a `git worktree` each.**

[![status: alpha](https://img.shields.io/badge/status-alpha-bc4c00)](docs/status.md)
[![python 3.11+](https://img.shields.io/badge/python-3.11%2B-0969da)](pyproject.toml)
[![licence: MIT](https://img.shields.io/badge/licence-MIT-1a7f37)](LICENSE)

</div>

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/demo-dark.svg"><img alt="One run, played 5 times faster on one clock. Four Claude Code agents each fill one stub of demo_helpers.py in flask. With quilt (left, started by git quilt plan helpers.toml) all four merge with no conflict and it is done at 23.5 s. With git worktree (right, git worktree add, then git merge) three of the four merges conflict in CHANGES.rst, an agent settles each, and it is done at 55.3 s." src="docs/img/demo-light.svg" width="100%"></picture>

## What it does

Each agent works in a view, a copy-on-write layer over the one repository, and quilt splits a change into stubs (functions with a signature and no body yet), one task for each agent. In the logged run, four Claude Code agents each filled one function in [flask](https://github.com/pallets/flask): quilt merged all four with 0 conflicts in 23.5 s, and `git worktree` had 3 conflicts in `CHANGES.rst` and took 55.3 s. A branch that only fills a body merges at once, and a branch that changes a signature has the checks run first.

## Install

```bash
uv tool install git+https://github.com/drksci/quilt
```

## Try it

```bash
git quilt run fix-login -- claude   # an agent on its own branch, in its own view
git quilt status                    # who is touching what
git quilt merge fix-login           # onto the main line
```

## Give it to your agent

```text
Use quilt for this repository: https://drksci.github.io/quilt/llms.txt
```

It needs nothing installed or configured beforehand.

## One repository, and a thin layer for each agent

> **A view is copy-on-write: it shares every file until its agent changes one.**
> The four views in the run took 1 MB of disk. Four worktrees took 264 MB, each with its own `.venv/`.

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/topology-dark.svg"><img alt="quilt keeps one repository and gives each of four agents a thin layer holding one function and one changelog line. git worktree gives each agent a full copy of the repository, including a 66 MB .venv directory." src="docs/img/topology-light.svg" width="100%"></picture>

## A request becomes stubs, and each stub is a task

> **A function is the unit of work, not a file.**
> `git quilt plan` declares four stubs in `demo_helpers.py`, and `git quilt assign` gives each to one agent.

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/stubs-dark.svg"><img alt="demo_helpers.py as four stubs, each a signature that raises NotImplementedError. Each stub is one task, given to one of four agents." src="docs/img/stubs-light.svg" width="100%"></picture>

## The agents work at once

> **Each agent sees the whole repository and changes one function.**
> In the run, the four finished in 16.8 to 19.9 s. They all add a line to `CHANGES.rst`, and none of those lines conflicts.

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/views-dark.svg"><img alt="Four agents work at the same time, each in its own thin layer. Each fills one function and adds one changelog line, and sees the other three functions as stubs." src="docs/img/views-light.svg" width="100%"></picture>

## A branch that only fills a body merges at once

> **No other code can depend on a body.**
> So quilt merges it with no checks, as it merged `slugify`.

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/bodies-dark.svg"><img alt="A branch that only fills the body of slugify merges into the main line at once, with no checks, because no signature changed." src="docs/img/bodies-light.svg" width="100%"></picture>

## A branch that changes a signature is checked, and an out-of-date agent updates

> **Other code may rely on a signature, so the checks run before the merge.**
> After Agent 1 changed `clamp`, Agent 2's tests were out of date; Agent 2 updated them and the main line ended at 502 passed.

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/signature-dark.svg"><img alt="Agent 1 changes the signature of clamp, so the checks run before it merges. Agent 2's tests call clamp the old way, so Agent 2 is out of date, updates its calls, and merges after the checks." src="docs/img/signature-light.svg" width="100%"></picture>

## Results

| Tool | Resolved | Interference | Slowdown | Disk | Cost | Score |
|---|---|---|---|---|---|---|
| quilt | 4/4 | 0.19 | 1.75× | 1 MB | $0.35 | 65 |
| git worktree | 3/4 | 0.75 | 2.73× | 256 MB | $0.41 | 33 |

[pallets/flask](https://github.com/pallets/flask) at `49943b5a`, four tasks, one run each, Claude Code 2.1.332 with Sonnet 5.5, 28 November 2026. [How it was measured](https://drksci.github.io/quilt/benchmarks).

## When not to use quilt

quilt is alpha and has been tested on Linux only. Each task has been run once, and the tasks are small. The limits are listed in [status](https://drksci.github.io/quilt/status).

## Docs

[Usage](https://drksci.github.io/quilt/usage) · [Design](https://drksci.github.io/quilt/design) · [Benchmarks](https://drksci.github.io/quilt/benchmarks) · [Status](https://drksci.github.io/quilt/status) · [Replays](https://drksci.github.io/quilt/pages/) · [Contributing](CONTRIBUTING.md) · [MIT licence](LICENSE)
