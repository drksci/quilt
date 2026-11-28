<div align="center">

<img src="docs/pages/logo.svg" width="56" alt="">

# quilt

**Many agents, one repository, no worktrees.**

Git subcommands for running coding agents side by side.

[![status: alpha](https://img.shields.io/badge/status-alpha-bc4c00)](https://drksci.github.io/quilt/status)
[![licence: MIT](https://img.shields.io/badge/licence-MIT-1a7f37)](LICENSE)

[Start](#start) · [The problem](#the-problem) · [The idea](#the-idea) · [No trace](#you-will-not-notice-it) · [Side by side](#side-by-side) · [Benchmark](#benchmark) · [Docs](https://drksci.github.io/quilt/usage)

<picture>
<source media="(prefers-color-scheme: dark) and (max-width: 640px)" srcset="docs/img/hero-tall-dark.svg">
<source media="(max-width: 640px)" srcset="docs/img/hero-tall-light.svg">
<source media="(prefers-color-scheme: dark)" srcset="docs/img/hero-dark.svg">
<img alt="The same four-agent request run with a git worktree each, which makes four full copies with dependencies installed in each (94 MB), and with quilt, which makes one repository and four thin views with nothing to install (41 MB); both merged every part and passed 76 of 79 withheld tests." src="docs/img/hero-light.svg" width="100%">
</picture>

</div>

## Start

Nothing to install. Paste this to your coding agent:

```text
Use quilt for this repository: https://drksci.github.io/quilt/llms.txt
```

The agent reads that page and runs quilt itself, through `uvx`. It needs `git` and `uv`.

## The problem

Those four agents, given one change, get in each other's way. The usual fix is a `git worktree` each, and that has its own costs:

- **A copy each.** Every worktree needs its dependencies installed again. On httpx that was 94 MB for four agents ([evidence](https://drksci.github.io/quilt/status#the-first-real-task-with-real-agents-and-the-rerun-with-an-outline)).
- **Nobody can build.** One agent calls code another has not written yet ([evidence](https://drksci.github.io/quilt/status#the-first-real-task-with-real-agents-and-the-rerun-with-an-outline)).
- **It ends in conflicts.** Four agents each add a changelog line, and in one recorded run three of the four merges collided ([evidence](https://drksci.github.io/quilt/status#real-agents-both-ways)).
- **Nothing guards the main line.** A signature change merges cleanly and breaks its callers ([evidence](https://drksci.github.io/quilt/scenarios#5-an-agent-changes-a-signature-that-another-agents-branch-calls)).

## The idea

quilt removes each of these with a habit from testing. To test code that calls a service nobody has written yet, you mock the service: agree the interface, fake the body, build against it. quilt does the same in the repository, so agents can build against each other's unfinished work.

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

Now `httpx.get(url, proxy=...)` runs in every agent's view from the start. A patch is whatever size the work is ([evidence](https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_patches.py)). The comment goes wherever a comment can:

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

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/icons/branch-dark.svg"><img alt="" src="docs/img/icons/branch-light.svg" width="20" height="20" align="top"></picture> **3. Branch out, a view each.** A view is a thin layer over the one repository. The installed dependencies are already there, so nobody waits for an install ([evidence](https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_views.py)).

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/topology-dark.svg"><img alt="quilt keeps one repository and gives each of four agents a thin layer that holds only what that agent changed. git worktree gives each agent a full copy of the repository, including its installed dependencies." src="docs/img/topology-light.svg" width="100%"></picture>

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/icons/join-dark.svg"><img alt="" src="docs/img/icons/join-light.svg" width="20" height="20" align="top"></picture> **4 to 7. Each agent fills its patch; merge each fill, no checks.** Filling in a stand-in cannot break anyone, so it merges at once ([evidence](https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_merge.py)). Changing a signature can, so the checks run first, the agents that call it are out of date and update, and when no patch is open the plan merges as one change.

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/bodies-dark.svg"><img alt="A branch that only fills a body merges into the main line at once. A branch that changes a signature has the checks run first." src="docs/img/bodies-light.svg" width="100%"></picture>

## You will not notice it

Those steps leave nothing behind, because quilt is meant to stay out of the way, for the agent and for you.

- **Nothing is added to the repository.** No config file, no hooks, no service running in the background. quilt keeps its state inside `.git`, under `.git/quilt/` and `refs/quilt/` ([design](https://drksci.github.io/quilt/design#where-the-model-comes-from)).
- **Agents use Git as they always do.** Inside a view an agent edits, commits and pushes as usual. Each branch is an ordinary Git branch, and each merge an ordinary merge commit ([evidence](https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_merge.py)).
- **Your checkout is left alone.** While agents work, the main checkout is not switched and not written to. It changes only when a branch merges into the branch you have checked out ([evidence](https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_views.py)).
- **Work is not lost.** When a command in a view ends, what it wrote is committed to its branch ([evidence](https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_views.py)).
- **It cleans up after itself.** A merged branch's view is removed. The main line never carries a stand-in or a `quilt:patch` comment ([evidence](https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_patches.py)).
- **It tells the agent what to do next.** Every refusal names the command that fixes it, so the agent carries on without you ([evidence](https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_merge.py)).

## Side by side

What is left to compare is the result, against a worktree each. Both pictures are drawn from recorded runs.

**Four agents, one file, one changelog.** Each worktree's changelog line collides at merge. quilt keeps every line ([evidence](https://drksci.github.io/quilt/status#real-agents-both-ways)).

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/conflict-dark.svg"><img alt="Four agents add to one file and one changelog. With a worktree each, three of four merges conflict in the changelog and are settled by hand. With quilt the file is four patches, each agent fills its own, and no merge conflicts." src="docs/img/conflict-light.svg" width="100%"></picture>

**One agent changes a function another calls.** With worktrees both merge cleanly and the main line breaks. quilt runs the checks first and tells the caller to update ([evidence](https://drksci.github.io/quilt/scenarios#5-an-agent-changes-a-signature-that-another-agents-branch-calls)).

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/breaks-dark.svg"><img alt="One agent changes a signature and another still calls the old one. With a worktree each, both merge cleanly and the main line fails its tests. With quilt the checks run first, the other agent is out of date, updates, and merges." src="docs/img/breaks-light.svg" width="100%"></picture>

| When | git worktree | quilt |
|---|---|---|
| Agents start | A full copy each, dependencies installed again | A thin layer each |
| An agent needs code another is still writing | It waits, or guesses the shape | The stand-in is already there |
| Every agent adds a changelog line | Conflict at merge | Every line kept |
| A signature changes under a caller | Merges cleanly, main line breaks | Checks run first, caller is told |
| Two agents edit the same function | Found at merge | Shown by `git quilt status` while they work |

Every case, with real output: [Scenarios](https://drksci.github.io/quilt/scenarios). [How it works](https://drksci.github.io/quilt/design) has the rules in full.

## Benchmark

The same comparison over whole tasks: four on [flask](https://github.com/pallets/flask), four Claude Code agents (Sonnet 5.5) at once, one run per task.

| Tool | Tasks resolved | Disk added | Agent cost | Score |
|---|---|---|---|---|
| **quilt** | **4/4** | **1 MB** | **$0.35** | **65** |
| git worktree | 3/4 | 256 MB | $0.41 | 33 |

[Watch the runs side by side](https://drksci.github.io/quilt/pages/) · [Method](https://drksci.github.io/quilt/benchmarks)

## Status

These results are early. Alpha, tested on Linux only. Each task has been run once, and the flask tasks are small. On the one larger task so far, the httpx request above with both tools starting from the same outline, each passed 76 of 79 withheld tests and neither had a merge refused. quilt used 3 MB of disk against 94 MB, but took 229 s against 72 s: two of its agents each lost 120 s when their test runs clashed on one fixed port ([evidence](https://drksci.github.io/quilt/status#the-first-real-task-with-real-agents-and-the-rerun-with-an-outline)). [Status](https://drksci.github.io/quilt/status) lists what is built and what is not verified.

[Usage](https://drksci.github.io/quilt/usage) · [How it works](https://drksci.github.io/quilt/design) · [Benchmarks](https://drksci.github.io/quilt/benchmarks) · [Contributing](CONTRIBUTING.md) · [MIT licence](LICENSE)
