<div align="center">

<img src="docs/pages/logo.svg" width="56" alt="">

# quilt

**Many agents, one repository, no worktrees.**

Git subcommands for running coding agents side by side.

[![status: alpha](https://img.shields.io/badge/status-alpha-bc4c00)](https://drksci.github.io/quilt/status)
[![checks](https://github.com/drksci/quilt/actions/workflows/check.yml/badge.svg?branch=main)](https://github.com/drksci/quilt/actions/workflows/check.yml)
[![licence: MIT](https://img.shields.io/badge/licence-MIT-1a7f37)](LICENSE)

[Try it](#try-it) · [Why](#why) · [How it works](#how-it-works) · [Against worktrees](#against-a-worktree-each) · [Results](#results) · [Docs](https://drksci.github.io/quilt/usage)

<picture>
<source media="(prefers-color-scheme: dark) and (max-width: 640px)" srcset="docs/img/hero-tall-dark.svg">
<source media="(max-width: 640px)" srcset="docs/img/hero-tall-light.svg">
<source media="(prefers-color-scheme: dark)" srcset="docs/img/hero-dark.svg">
<img alt="One request to WordPress, split across four agents, on one console screen. Each agent works in a view of its own over the one repository. The change is laid out as patches, each agent fills its own, and each merges when done. Then the same request run both ways, with no model: 207 of 207 withheld tests pass with both, a git worktree each adds 414 MB and four set-ups, quilt adds 1 MB." src="docs/img/hero-light.svg" width="100%">
</picture>

</div>

## Try it

Nothing to install. Paste this to your coding agent:

```text
Use quilt for this repository: https://drksci.github.io/quilt/llms.txt
```

The agent reads that page and runs quilt itself through `uvx`. It needs `git`, `uv` and for now a Rust toolchain.

## Why

Give four agents one change and they get in each other's way. The usual fix is a `git worktree` each. That keeps them apart, and it costs something at every step:

| With a worktree each | Seen in |
|---|---|
| Every agent gets a full copy and sets it up again | WordPress, four agents: 341 to 583 MB over seven changes, against 1 MB ([runs](https://drksci.github.io/quilt/status#wordpress-seven-real-changes-both-ways)) |
| Every agent gets a full copy and installs the dependencies again | httpx, four agents: 94 MB, installed four times ([run](https://drksci.github.io/quilt/status#the-first-real-task-with-real-agents-and-the-rerun-with-an-outline)) |
| Every agent adds a changelog line, and the lines collide | flask, a small task: three of four merges refused ([run](https://drksci.github.io/quilt/status#real-agents-both-ways)) |
| A signature change merges cleanly and breaks its callers | flask, a small task: the main line left failing ([run](https://drksci.github.io/quilt/status#real-agents-both-ways)) |

These are one run each. On the larger httpx task the worktrees had no conflict: what they cost there was the copies and the installs.

quilt keeps the one repository and goes after each of these.

## How it works

Four ideas. Each is useful alone, and each builds on the one before.

### 1. One repository, a view each

An agent works in a view: a thin layer over the one repository that holds only what that agent changed. The agent sees the whole repository at its usual path, on its own branch, with the installed dependencies already there, so nobody waits for an install. On Linux the layer is an overlay mount; elsewhere it is a clone or a copy ([tests](https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_views.py)).

### 2. The change is laid out before anyone starts

You already do this in tests. To test code that calls a service nobody has written yet, you mock it: agree the interface, fake the body, build against it. quilt does that in the repository.

Take a real request from [httpx](https://github.com/encode/httpx/commit/f8981f3d). Before the agents start, the shared piece goes in with its final shape and a stand-in body:

```python
# httpx/_client.py, in the outline
def _get_proxy_map(self, proxy, proxies, allow_env_proxies):
    # quilt:patch proxy.map
    ...  # a stand-in, so everything that calls this already runs
```

quilt calls that piece a patch, as in a patchwork quilt (not a diff file). Whoever plans the work writes it, usually the agent you asked. The comment is how it follows the piece, so a rename or a move does not lose it. `Client` and `AsyncClient` already call `_get_proxy_map`, so the other three agents build from the first minute, and one agent writes the real body and deletes the comment.

The commit that holds the patches is the outline. A plan names the outline's branch, the check command, and who fills what:

```toml
name = "proxy"            # the branch that holds the outline
check = "pytest -q"       # run on the outline, and wherever a merge needs it

[[fill]]
branch = "client"
patches = ["proxy.map"]
run = "claude -p 'Fill in _get_proxy_map in httpx/_client.py. Keep its signature.'"

[[fill]]
branch = "api"
run = "claude -p 'Add proxy= to every top-level function in httpx/_api.py.'"
```

`git quilt plan proxy.toml` checks the outline, starts every fill at once in a view of its own, and merges each as it finishes.

A patch is whatever size the work is ([tests](https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_patches.py)):

| Patch | Where the comment goes | quilt reports it as |
|---|---|---|
| A function or method | in its body or doc comment | `httpx/_client.py::BaseClient._get_proxy_map` |
| A whole class | in the class's doc comment | `app/cache.py::Cache` |
| A whole file | on its first line | `docs/caching.md:1` |
| A config or SQL block | on the line above it | `deploy/config.yaml:1` |

### 3. Work merges as it finishes, and the main line is guarded

quilt reads what a branch changed. Filling in a body cannot break anyone, so it merges at once. Changing a signature (a name, its parameters) can, so the plan's check runs first, and any agent whose branch calls it is told what changed and updates ([tests](https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_merge.py)). A branch cannot merge with its own patch still open, and the main line never carries a stand-in.

A small example on flask, drawn from its recorded run:

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/breaks-dark.svg"><img alt="One agent changes a signature and another still calls the old one. With a worktree each, both merge cleanly and the main line fails its tests. With quilt the checks run first, the other agent is out of date, updates, and merges." src="docs/img/breaks-light.svg" width="100%"></picture>

### 4. Tests that do not collide

Two agents running the same test suite fight over the same port. `git quilt alone -- pytest` runs a command with a localhost of its own, and every check quilt runs is run that way. Checked by hand on httpx: two test runs started together took 3.7 s and 4.2 s alone; started plainly, one finished with 30 failures and the other had not returned after a minute. It has not yet been shown in a run with agents ([measured](https://drksci.github.io/quilt/status#the-first-real-task-with-real-agents-and-the-rerun-with-an-outline), [tests](https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_alone.py)).

## You will not notice it

quilt is meant to stay out of the way, for the agent and for you.

- **quilt adds nothing to the repository.** No config file, no hooks, no service in the background. Its state lives inside `.git`. A plan file is yours to keep or throw away, and a patch comment is gone by the time its work merges ([design](https://drksci.github.io/quilt/design)).
- **Agents use Git as they always do.** Inside a view an agent edits, commits and pushes as usual. Each branch is an ordinary branch and each merge an ordinary merge commit ([tests](https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_merge.py)).
- **Your checkout is left alone.** While agents work, the main checkout is not switched and not written to ([tests](https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_views.py)).
- **Work is not lost.** When a command in a view ends, what it wrote is committed to its branch. If the agent is killed half-way, the next command saves it ([scenario 11](https://drksci.github.io/quilt/scenarios)).
- **It cleans up after itself.** A merged branch's view is removed ([tests](https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_merge.py)).
- **It says what to do next.** Every refusal names the command that fixes it, so the agent carries on without you.

## Against a worktree each

Twenty-five cases of parallel work, each run both ways with the real output, are on the [Scenarios](https://drksci.github.io/quilt/scenarios) page. quilt handles 13 and flags 9 early. Two behave as in Git and one, a formatter run over files others are editing, is not handled; the page says which. The ones met most often:

| When | git worktree | quilt |
|---|---|---|
| Agents start | A full copy each, installed again | A thin view each |
| An agent needs code another is still writing | It waits, or guesses the shape | The stand-in is already there |
| Two agents fill the same piece | Conflict at the second merge | Shown by `git quilt status` while they work |
| Every agent adds a changelog line | Conflict at merge | Every line kept |
| A signature changes under a caller | Merges cleanly, main line breaks | Checks run first, caller is told |
| An agent says done and leaves the stand-in | It merges and ships | Merge refused until it is filled |
| Two agents run the tests at once | They share one port | `git quilt alone` gives each its own |

The changelog case, on a small flask example drawn from its recorded run:

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/conflict-dark.svg"><img alt="Four agents add to one file and one changelog. With a worktree each, three of four merges conflict in the changelog and are settled by hand. With quilt the file is four patches, each agent fills its own, and no merge conflicts." src="docs/img/conflict-light.svg" width="100%"></picture>

## Results

Seven real changes from WordPress's history, three of them security fixes, each split four ways and run with both tools. No model is involved: the change's own diff stands in for the agents, so this measures the tools and nothing else.

| Change | Withheld tests passing, both tools | Disk, worktrees | Disk, quilt | Time, worktrees | Time, quilt |
|---|---|---|---|---|---|
| [one careful helper for stripping script tags](https://github.com/WordPress/wordpress-develop/commit/8c0adc93) | 207 of 207 | 414 MB | 1 MB | 4.0 s | 2.8 s |
| [three holes in the Secrets API](https://github.com/WordPress/wordpress-develop/commit/9f50c08c) | 63 of 63 | 583 MB | 1 MB | 5.4 s | 5.4 s |
| [bcrypt for passwords, BLAKE2b for keys](https://github.com/WordPress/wordpress-develop/commit/f444639e) | 195 of 195 | 490 MB | 1 MB | 5.9 s | 2.7 s |
| [one public answer to 'does this theme have a theme.json'](https://github.com/WordPress/wordpress-develop/commit/6a9e92dc) | 20 of 20 | 341 MB | 1 MB | 6.6 s | 2.2 s |
| [abilities declare the capabilities they need](https://github.com/WordPress/wordpress-develop/commit/1881d63d) | 180 of 180 | 543 MB | 1 MB | 6.3 s | 3.0 s |
| [unicode email addresses](https://github.com/WordPress/wordpress-develop/commit/2001ef14) | 300 of 300 | 524 MB | 1 MB | 5.5 s | 3.1 s |
| [revisions and autosaves for templates in the REST API](https://github.com/WordPress/wordpress-develop/commit/1f51e1f4) | 22 of 22 | 414 MB | 1 MB | 5.2 s | 2.6 s |

Every merge was accepted by both. The worktree time is mostly setting up four copies ([figures and method](https://drksci.github.io/quilt/status#wordpress-seven-real-changes-both-ways)).

One task has been run by real agents with both tools starting from the same outline: an httpx request, four Claude Code agents (Sonnet 5.5), one run.

| | git worktree | quilt | quilt, second run |
|---|---|---|---|
| Withheld tests passing | 76 of 79 | 76 of 79 | 76 of 79 |
| Merges refused | 0 | 0 | 0 |
| Dependencies installed | 4 times | never | never |
| Disk added | 94 MB | 3 MB | 41 MB |
| Agent cost | $0.64 | $0.83 | $0.73 |
| Wall time | 72 s | 229 s | 791 s |

quilt matched the result with no install and less disk. It cost more and it was slower, by 3 times and then by 11. In each of its runs one agent's test command stalled, as far as the log shows on a port another agent's tests were holding. `git quilt alone` is meant for that, and in the second run the agents did not use it, so it is not yet shown to help in a real run. Giving every view private ports with nothing to ask for is the work in hand ([all figures and the step-by-step log](https://drksci.github.io/quilt/status#the-first-real-task-with-real-agents-and-the-rerun-with-an-outline)).

Earlier, on four small flask tasks with one run each, quilt left the main line passing in all four and the worktrees in three. quilt was faster on two (24 s against 55 s, 39 s against 72 s) and slower on two (11 s against 9 s, 34 s against 14 s) ([figures](https://drksci.github.io/quilt/benchmarks), [replays](https://drksci.github.io/quilt/pages/)).

Thirteen tasks from the history of httpx, click, attrs, commander.js, cobra, ripgrep, bat, jq, yt-dlp, black and Git itself are checked (each one's own tests fail before the change and pass after) and no agent has run them yet ([method](https://drksci.github.io/quilt/benchmarks)).

## Status

Alpha, and nothing is released yet. The tests pass on Linux and macOS in CI. The thin overlay view is Linux only: on macOS a view is a clone or a copy, the overlay tests are skipped there, and nobody has used it on a Mac yet. quilt is written in Rust, and the paste-to-agent line compiles it on first use until a release with ready binaries exists. [Status](https://drksci.github.io/quilt/status) lists what is built, what is measured and what is not verified.

[Usage](https://drksci.github.io/quilt/usage) · [How it works](https://drksci.github.io/quilt/design) · [Scenarios](https://drksci.github.io/quilt/scenarios) · [Benchmarks](https://drksci.github.io/quilt/benchmarks) · [Contributing](CONTRIBUTING.md) · [MIT licence](LICENSE)
