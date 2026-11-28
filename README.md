<div align="center">

<img src="docs/pages/logo.svg" width="56" alt="">

# quilt

**Many agents, one repository, no worktrees.**

Git subcommands for running coding agents side by side.

[![status: alpha](https://img.shields.io/badge/status-alpha-bc4c00)](https://drksci.github.io/quilt/status)
[![licence: MIT](https://img.shields.io/badge/licence-MIT-1a7f37)](LICENSE)

[Install](#install) · [The idea](#the-idea) · [Side by side](#side-by-side) · [Benchmark](#benchmark) · [Docs](https://drksci.github.io/quilt/usage)

</div>

## Install

```bash
uv tool install git+https://github.com/drksci/quilt
```

Then give your agent one line:

```text
Use quilt for this repository: https://drksci.github.io/quilt/llms.txt
```

## The idea

You already do this in tests. To test code that calls a service nobody has written yet, you mock the service: agree the interface, fake the body, build against it.

quilt does the same in the repository, so agents can build against each other's unfinished work.

Take a real request from [httpx](https://github.com/encode/httpx/commit/f8981f3d):

> add a `proxy=` argument everywhere `proxies=` is accepted, and deprecate `proxies`

quilt takes it in seven steps. Step 1 is the request, above; steps 2 to 7 follow.

<picture>
<source media="(prefers-color-scheme: dark) and (max-width: 640px)" srcset="docs/img/flow-tall-dark.svg">
<source media="(max-width: 640px)" srcset="docs/img/flow-tall-light.svg">
<source media="(prefers-color-scheme: dark)" srcset="docs/img/flow-dark.svg">
<img alt="The request flows in seven steps: 1, a request arrives. 2, outline the shared patches. 3, branch out, a view each. 4, each agent fills its patch. 5, merge each fill, no checks. 6, only if a signature changes, checks run and callers update, then back to merging. 7, the plan merges as one change. With a worktree each there is no outline, and each agent gets a full copy with its dependencies installed again." src="docs/img/flow-light.svg" width="100%">
</picture>

Four agents: the client, the top-level functions, the command line, the docs. The top-level functions call `Client(proxy=...)`. The client's agent has not written that yet.

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/icons/plan-dark.svg"><img alt="" src="docs/img/icons/plan-light.svg" width="20" height="20" align="top"></picture> **2. Outline the shared patches (stub the seams).** Before anyone starts, the shared pieces go in with their final shape and a stand-in body. quilt calls each one a patch and tracks it by its comment.

```python
# httpx/_types.py
ProxyTypes = Union[URLTypes, "Proxy"]

# httpx/_client.py
class Client:
    def __init__(self, *, proxy: Optional[ProxyTypes] = None, proxies=None, ...):
        # quilt:patch client-proxy for agent-1
        ...  # stand-in: takes proxy= and does nothing with it yet
```

Now `httpx.get(url, proxy=...)` runs in every agent's view from the start. A patch is whatever size the work is. The comment goes wherever a comment can:

| Patch | Where the comment goes | quilt reports it as |
|---|---|---|
| A function or method | in its body or doc comment | `httpx/_client.py::Client.__init__` |
| A whole class | in the class's doc comment | `app/cache.py::Cache` |
| A whole file | on its first line | `docs/caching.md:1` |
| A config or SQL block | on the line above it | `deploy/config.yaml:1` |

```yaml
# quilt:patch cache-config for agent-3
cache:
  max_items: 0
```

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/icons/branch-dark.svg"><img alt="" src="docs/img/icons/branch-light.svg" width="20" height="20" align="top"></picture> **3. Branch out, a view each.** A view is a thin layer over the one repository. The installed dependencies are already there, so nobody waits for an install.

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/topology-dark.svg"><img alt="quilt keeps one repository and gives each of four agents a thin layer that holds only what that agent changed. git worktree gives each agent a full copy of the repository, including its installed dependencies." src="docs/img/topology-light.svg" width="100%"></picture>

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/icons/join-dark.svg"><img alt="" src="docs/img/icons/join-light.svg" width="20" height="20" align="top"></picture> **4 to 7. Each agent fills its patch; merge each fill, no checks.** Filling in a stand-in cannot break anyone, so it merges at once. Changing a signature can, so the checks run first, the agents that call it are out of date and update, and when no patch is open the plan merges as one change.

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/bodies-dark.svg"><img alt="A branch that only fills a body merges into the main line at once. A branch that changes a signature has the checks run first." src="docs/img/bodies-light.svg" width="100%"></picture>

## Side by side

The same work, with a worktree each and with quilt. Both pictures are drawn from recorded runs.

**Four agents, one file, one changelog.** Each worktree's changelog line collides at merge. quilt keeps every line.

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/conflict-dark.svg"><img alt="Four agents add to one file and one changelog. With a worktree each, three of four merges conflict in the changelog and are settled by hand. With quilt the file is four patches, each agent fills its own, and no merge conflicts." src="docs/img/conflict-light.svg" width="100%"></picture>

**One agent changes a function another calls.** With worktrees both merge cleanly and the main line breaks. quilt runs the checks first and tells the caller to update.

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/breaks-dark.svg"><img alt="One agent changes a signature and another still calls the old one. With a worktree each, both merge cleanly and the main line fails its tests. With quilt the checks run first, the other agent is out of date, updates, and merges." src="docs/img/breaks-light.svg" width="100%"></picture>

| When | git worktree | quilt |
|---|---|---|
| Agents start | A full copy each, dependencies installed again | A thin layer each |
| An agent needs code another is still writing | It waits, or guesses the shape | The stand-in is already there |
| Every agent adds a changelog line | Conflict at merge | Every line kept |
| A signature changes under a caller | Merges cleanly, main line breaks | Checks run first, caller is told |
| Two agents edit the same function | Found at merge | Shown by `git quilt status` while they work |

[How it works](https://drksci.github.io/quilt/design) has the rules in full.

## Benchmark

Four tasks on [flask](https://github.com/pallets/flask), four Claude Code agents (Sonnet 5.5) at once, one run per task.

| Tool | Tasks resolved | Disk added | Agent cost | Score |
|---|---|---|---|---|
| **quilt** | **4/4** | **1 MB** | **$0.35** | **65** |
| git worktree | 3/4 | 256 MB | $0.41 | 33 |

[Watch the runs side by side](https://drksci.github.io/quilt/pages/) · [Method](https://drksci.github.io/quilt/benchmarks)

## Status

Alpha. Tested on Linux only. Each task has been run once, and the flask tasks are small. On the one larger task run so far, the httpx request above, quilt used 2 MB of disk against 91 MB but took 152 s against 64 s, because that run did not stub the seams first. [Status](https://drksci.github.io/quilt/status) lists what is built and what is not verified.

[Usage](https://drksci.github.io/quilt/usage) · [How it works](https://drksci.github.io/quilt/design) · [Benchmarks](https://drksci.github.io/quilt/benchmarks) · [Contributing](CONTRIBUTING.md) · [MIT licence](LICENSE)
