<div align="center">

<img src="docs/pages/logo.svg" width="56" alt="">

# quilt

**Git subcommands that let several coding agents work on one repository at once, without a `git worktree` each.**

[![status: alpha](https://img.shields.io/badge/status-alpha-bc4c00)](https://drksci.github.io/quilt/status)
[![licence: MIT](https://img.shields.io/badge/licence-MIT-1a7f37)](LICENSE)

</div>

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/topology-dark.svg"><img alt="quilt keeps one repository and gives each of four agents a thin layer that holds only what that agent changed. git worktree gives each agent a full copy of the repository, including its installed dependencies." src="docs/img/topology-light.svg" width="100%"></picture>

## Highlights

- **No copy per agent.** Each agent works in a view: a copy-on-write layer over the one repository, with the installed dependencies already there. Four views added about 1 MB where four worktrees added 256 MB.
- **Work is shared by function, not by file.** A change is laid out as patches: each is a function with its final signature and a stand-in body, given to one agent.
- **Finished work merges at once.** A branch that only fills in a body merges with no checks, because no other code can depend on a body.
- **The main line stays working.** A branch that changes a signature has the repository's checks run before it merges, and any agent it leaves out of date is told what changed.
- **Lists do not conflict.** Two agents that each add a line to the changelog both keep their line.
- **Plain Git underneath.** A branch is an ordinary Git branch. Nothing is installed in the repository.

## Install

```bash
uv tool install git+https://github.com/drksci/quilt
```

## Try it

```bash
git quilt run fix-login -- claude   # an agent on its own branch, in its own view
git quilt status                    # who is changing what
git quilt merge fix-login           # onto the main line
```

Or give your agent this line and let it drive:

```text
Use quilt for this repository: https://drksci.github.io/quilt/llms.txt
```

## A patch

Here a patch is a piece of the change, as in a patchwork quilt, not a diff file. A comment marks it, so quilt still finds it if an agent renames or moves the function. Its body returns the examples, so every other branch builds and tests before it is filled.

```python
def slugify(text):
    """Lower-case text, with its words joined by hyphens.

    slugify("Hello World")  ->  "hello-world"
    slugify("  a  b ")      ->  "a-b"
    """
    # quilt:patch slugify for agent-1
    if text == "Hello World":
        return "hello-world"
    if text == "  a  b ":
        return "a-b"
    raise NotImplementedError("slugify: only the examples above work until this patch is filled")
```

The agent it is given to writes the real body and deletes the marker. [How it works](https://drksci.github.io/quilt/design) walks through each part with pictures.

## Results

Four tasks on [flask](https://github.com/pallets/flask) at `49943b5a`, four Claude Code agents (Sonnet 5.5) working at once on each, one run per task.

| Tool | Tasks resolved | Disk added | Agent cost | Score |
|---|---|---|---|---|
| quilt | 4/4 | 1 MB | $0.35 | 65 |
| git worktree | 3/4 | 256 MB | $0.41 | 33 |

[Watch the runs replayed side by side](https://drksci.github.io/quilt/pages/) · [How it was measured](https://drksci.github.io/quilt/benchmarks)

## When not to use quilt

quilt is alpha and has been tested on Linux only. Each task has been run once, and the tasks are small. [Status](https://drksci.github.io/quilt/status) lists what is built and what is not verified.

## Docs

[Usage](https://drksci.github.io/quilt/usage) · [How it works](https://drksci.github.io/quilt/design) · [Benchmarks](https://drksci.github.io/quilt/benchmarks) · [Status](https://drksci.github.io/quilt/status) · [Replays](https://drksci.github.io/quilt/pages/) · [Contributing](CONTRIBUTING.md) · [MIT licence](LICENSE)
