<div align="center">

<img src="docs/pages/logo.svg" width="56" alt="">

# quilt

**Many agents, one repository, no worktrees.**

Git subcommands for running coding agents side by side.

[![status: alpha](https://img.shields.io/badge/status-alpha-bc4c00)](https://drksci.github.io/quilt/status)
[![licence: MIT](https://img.shields.io/badge/licence-MIT-1a7f37)](LICENSE)

[Install](#install) · [Why](#what-goes-wrong-with-a-worktree-each) · [Concepts](#concepts) · [Together](#together) · [Benchmark](#benchmark) · [Docs](https://drksci.github.io/quilt/usage)

</div>

## Install

```bash
uv tool install git+https://github.com/drksci/quilt
```

```bash
git quilt run fix-login -- claude   # an agent on its own branch
git quilt status                    # who is changing what
git quilt merge fix-login           # onto the main line
```

Or hand your agent one line:

```text
Use quilt for this repository: https://drksci.github.io/quilt/llms.txt
```

## What goes wrong with a worktree each

Four agents, one request. Each friction point below was seen in the benchmark runs.

| When | git worktree | quilt |
|---|---|---|
| Agents start | Each gets a full copy and installs the dependencies again | Each gets a thin layer over the one repository |
| Four agents add to one new file | Each writes its own version of the file. Three of four merges conflict | The file is laid out first as four patches. Each agent fills its own. No conflict |
| Every agent adds a changelog line | The lines collide at merge | Every line is kept |
| One agent changes a function others call | It merges cleanly and the main line breaks | The checks run before it merges. The callers are told and update |
| Two agents edit the same function | Found at merge, after the work is done | Shown by `git quilt status` while they work |

## Concepts

Three ideas. Each works alone.

### 1. A view

Each agent gets a thin layer over the one repository. It holds only what that agent changed. The installed dependencies are already there.

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/topology-dark.svg"><img alt="quilt keeps one repository and gives each of four agents a thin layer that holds only what that agent changed. git worktree gives each agent a full copy of the repository, including its installed dependencies." src="docs/img/topology-light.svg" width="100%"></picture>

### 2. A patch

Any change is laid out as patches, as in a patchwork quilt. A patch is one piece of the change, given to one agent: a function, a class, a config section, a page of docs, a whole file. A comment marks it.

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/patches-dark.svg"><img alt="A file as four patches: each a function signature, a quilt:patch comment naming its agent, and a stand-in body." src="docs/img/patches-light.svg" width="100%"></picture>

```rust
/// slugify("Hello World") -> "hello-world"
// quilt:patch slugify for agent-1
pub fn slugify(text: &str) -> String {
    todo!("only the signature is final")
}
```

```yaml
# quilt:patch deploy-job for agent-2
deploy:
  steps: []
```

Each patch starts as a stand-in that keeps the repository building, so the other agents are not blocked. The agent does the real work and deletes the comment. quilt follows the comment, not the language, so it works in any file, and a rename or a move does not lose the patch.

### 3. The merge rule

A change nothing else depends on merges at once: a body filled in, a new function, a new line in a list. A change to something others use, such as a function's signature, has the checks run first.

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/bodies-dark.svg"><img alt="A branch that only fills a body merges into the main line at once. A branch that changes a signature has the checks run first." src="docs/img/bodies-light.svg" width="100%"></picture>

## Together

One request, four agents. The plan lays out four patches and assigns one to each agent. They work at the same time, and each merges when it is done.

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/views-dark.svg"><img alt="Four agents work at the same time, each in its own thin layer, and each merges into the main line as soon as it finishes." src="docs/img/views-light.svg" width="100%"></picture>

When one agent changes a signature, the checks run before it merges. Agents that call that function are told what changed and update.

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/signature-dark.svg"><img alt="One agent changes a signature, so the checks run before it merges, and an agent that calls the function is told its branch is out of date." src="docs/img/signature-light.svg" width="100%"></picture>

Lists such as a changelog merge by keeping every agent's line. Underneath, each branch is an ordinary Git branch.

[How it works](https://drksci.github.io/quilt/design) has the rules in full.

## Benchmark

Four tasks on [flask](https://github.com/pallets/flask), four Claude Code agents (Sonnet 5.5) at once, one run per task.

| Tool | Tasks resolved | Disk added | Agent cost | Score |
|---|---|---|---|---|
| **quilt** | **4/4** | **1 MB** | **$0.35** | **65** |
| git worktree | 3/4 | 256 MB | $0.41 | 33 |

[Watch the runs side by side](https://drksci.github.io/quilt/pages/) · [Method](https://drksci.github.io/quilt/benchmarks)

## Status

Alpha. Tested on Linux only. Each task has been run once, and the tasks are small. [Status](https://drksci.github.io/quilt/status) lists what is built and what is not verified.

[Usage](https://drksci.github.io/quilt/usage) · [How it works](https://drksci.github.io/quilt/design) · [Benchmarks](https://drksci.github.io/quilt/benchmarks) · [Contributing](CONTRIBUTING.md) · [MIT licence](LICENSE)
