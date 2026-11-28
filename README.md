<div align="center">

<img src="docs/pages/logo.svg" width="56" alt="">

# quilt

**Many agents, one repository, no worktrees.**

Git subcommands for running coding agents side by side.

[![status: alpha](https://img.shields.io/badge/status-alpha-bc4c00)](https://drksci.github.io/quilt/status)
[![licence: MIT](https://img.shields.io/badge/licence-MIT-1a7f37)](LICENSE)

[Try it](#try-it) · [Why](#why) · [How it works](#how-it-works) · [Against worktrees](#against-a-worktree-each) · [Results](#results) · [Docs](https://drksci.github.io/quilt/usage)

<picture>
<source media="(prefers-color-scheme: dark) and (max-width: 640px)" srcset="docs/img/hero-tall-dark.svg">
<source media="(max-width: 640px)" srcset="docs/img/hero-tall-light.svg">
<source media="(prefers-color-scheme: dark)" srcset="docs/img/hero-dark.svg">
<img alt="One request to httpx, given to four agents. quilt lays the change out piece by piece in the one repository, each agent fills its own pieces at the same time, and each merges when done, with nothing installed. With a git worktree each, the repository exists four times and is installed four times." src="docs/img/hero-light.svg" width="100%">
</picture>

</div>

## Try it

Nothing to install. Paste this to your coding agent:

```text
Use quilt for this repository: https://drksci.github.io/quilt/llms.txt
```

The agent reads that page and runs quilt itself through `uvx`. It needs `git` and `uv`.

## Why

Give four agents one change and they get in each other's way. The usual fix is a `git worktree` each. That keeps them apart, and it costs something at every step:

| With a worktree each | Seen |
|---|---|
| Every agent gets a full copy and installs the dependencies again | 94 MB for four agents on httpx ([run](https://drksci.github.io/quilt/status#the-first-real-task-with-real-agents-and-the-rerun-with-an-outline)) |
| One agent calls code another has not written yet, so it cannot build | the first httpx run, made with no outline ([run](https://drksci.github.io/quilt/status#the-first-real-task-with-real-agents-and-the-rerun-with-an-outline)) |
| Every agent adds a changelog line, and the lines collide | three of four merges refused ([run](https://drksci.github.io/quilt/status#real-agents-both-ways)) |
| A signature change merges cleanly and breaks its callers | [scenario 5](https://drksci.github.io/quilt/scenarios#5-an-agent-changes-a-signature-that-another-agents-branch-calls) |

quilt keeps the one repository and takes these away one at a time.

## How it works

Four ideas. Each is useful alone, and each builds on the one before.

### 1. One repository, a view each

An agent works in a view: a thin layer over the one repository that holds only what that agent changed. The installed dependencies are already there, so nobody waits for an install ([tests](https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_views.py)).

### 2. The change is laid out before anyone starts

You already do this in tests. To test code that calls a service nobody has written yet, you mock it: agree the interface, fake the body, build against it. quilt does that in the repository.

Take the request in the picture above, a real one from [httpx](https://github.com/encode/httpx/commit/f8981f3d). Before the agents start, the shared piece goes in with its final shape and a stand-in body:

```python
# httpx/_client.py, in the outline
def _get_proxy_map(self, proxy, proxies, allow_env_proxies):
    # quilt:patch proxy.map
    ...  # a stand-in, so everything that calls this already runs
```

quilt calls that a patch, as in a patchwork quilt. The comment is how it follows the piece, so a rename or a move does not lose it. `Client` and `AsyncClient` already call `_get_proxy_map`, so the other three agents build from the first minute, and one agent writes the real body and deletes the comment.

A patch is whatever size the work is ([tests](https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_patches.py)):

| Patch | Where the comment goes | quilt reports it as |
|---|---|---|
| A function or method | in its body or doc comment | `httpx/_client.py::BaseClient._get_proxy_map` |
| A whole class | in the class's doc comment | `app/cache.py::Cache` |
| A whole file | on its first line | `docs/caching.md:1` |
| A config or SQL block | on the line above it | `deploy/config.yaml:1` |

### 3. Work merges as it finishes, and the main line is guarded

Filling in a stand-in cannot break anyone, so it merges at once. Changing a signature can, so the checks run first, and any agent whose branch calls it is told what changed and updates ([tests](https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_merge.py)). A branch cannot merge with its own patch still open, and the main line never carries a stand-in.

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/breaks-dark.svg"><img alt="One agent changes a signature and another still calls the old one. With a worktree each, both merge cleanly and the main line fails its tests. With quilt the checks run first, the other agent is out of date, updates, and merges." src="docs/img/breaks-light.svg" width="100%"></picture>

### 4. Tests that do not collide

Two agents running the same test suite fight over the same port. `git quilt alone -- pytest` runs a command with a localhost of its own, and every check quilt runs is run that way. On httpx, two test runs started together took 3.7 s and 4.2 s alone; started plainly, one finished with 30 failures and the other had not returned after a minute ([measured](https://drksci.github.io/quilt/status#the-first-real-task-with-real-agents-and-the-rerun-with-an-outline), [tests](https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_alone.py)).

## You will not notice it

quilt is meant to stay out of the way, for the agent and for you.

- **Nothing is added to the repository.** No config file, no hooks, no service in the background. Its state lives inside `.git` ([design](https://drksci.github.io/quilt/design)).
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

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/conflict-dark.svg"><img alt="Four agents add to one file and one changelog. With a worktree each, three of four merges conflict in the changelog and are settled by hand. With quilt the file is four patches, each agent fills its own, and no merge conflicts." src="docs/img/conflict-light.svg" width="100%"></picture>

## Results

One real task so far has been run by real agents with both tools starting from the same outline: the httpx request above, four Claude Code agents (Sonnet 5.5), one run.

| | git worktree | quilt |
|---|---|---|
| Withheld tests passing | 76 of 79 | 76 of 79 |
| Merges refused | 0 | 0 |
| Dependencies installed | 4 times | never |
| Disk added | 94 MB | 3 MB, and 41 MB in a second run |
| Wall time | 72 s | 229 s, and 791 s in a second run |

quilt matched the result with less disk and no install, and it was slower. In both of its runs one agent's test command stalled on a port another agent's tests were holding. `git quilt alone` removes that when it is used, and in the second run the agents did not use it. Making it automatic is the next piece of work ([all figures and the step-by-step log](https://drksci.github.io/quilt/status#the-first-real-task-with-real-agents-and-the-rerun-with-an-outline)).

Thirteen tasks from the history of httpx, click, attrs, commander.js, cobra, ripgrep, bat, jq, yt-dlp, black and Git itself are verified and waiting to be run ([method](https://drksci.github.io/quilt/benchmarks)). Earlier, smaller runs on flask can be [replayed side by side](https://drksci.github.io/quilt/pages/).

## Status

Alpha. The tests pass on Linux and on macOS in CI, and nobody has used it on a Mac yet. A Rust build passes the same black-box suite as the Python one and is not the installed one yet. [Status](https://drksci.github.io/quilt/status) lists what is built, what is measured and what is not verified.

[Usage](https://drksci.github.io/quilt/usage) · [How it works](https://drksci.github.io/quilt/design) · [Scenarios](https://drksci.github.io/quilt/scenarios) · [Benchmarks](https://drksci.github.io/quilt/benchmarks) · [Contributing](CONTRIBUTING.md) · [MIT licence](LICENSE)
