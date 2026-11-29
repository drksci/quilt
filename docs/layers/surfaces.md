<div class="trail"><a href="#/">quilt</a><span><a href="#/layers/README">Layers</a></span><span>5 · Surfaces</span></div>

# Surfaces

How a person or an agent talks to quilt: the commands, the report of what is in flight, a survey of the repository's history, a briefing for an agent, and the same commands as tools over the Model Context Protocol. Built on every layer below.

## Philosophy

From the [root](intro.md#philosophy):

- **Leave nothing behind.** `git quilt init` reports what it found and writes nothing.
- **Every refusal says what to do next.**

Added here:

- **An agent has nothing new to learn.** It edits files and uses Git as it always does; quilt changes only where its edits go and where its commands run.
- **One answer, two shapes.** Every report is plain text for a person and JSON for an agent, and the tool server returns the same text a person sees.

## Paradigms

- **Git subcommands.** `git-quilt` on the `PATH` is found by Git as `git quilt`, as `git lfs` is.
- **Model Context Protocol.** JSON-RPC 2.0 over stdio, for an agent that has no shell.

## Commands

| Command | Does |
|---|---|
| `git quilt run BRANCH -- COMMAND` | Runs a command or an agent on a branch, in its view |
| `git quilt switch BRANCH` | Opens a shell on a branch |
| `git quilt alone -- COMMAND` | Runs a command with a private `localhost` and no outside network |
| `git quilt status` | Shows branches in flight, overlaps, patches and locks |
| `git quilt merge BRANCH` | Merges a branch, checking first if a signature changed |
| `git quilt plan FILE` | Runs a plan |
| `git quilt assign`, `lock`, `locks`, `unlock`, `pin` | Assigns, locks and lists |
| `git quilt clean BRANCH` | Deletes a branch's view; the branch stays |
| `git quilt brief`, `init`, `survey`, `units` | Reports, and writes nothing |
| `git quilt mcp` | Serves the commands as tools |

Every command, with its flags and real output, is in [Usage](usage.md#commands).

| | |
|---|---|
| Source | [`src/main.rs`](https://github.com/drksci/quilt/blob/main/src/main.rs) |

## Status

`git quilt status` shows each branch in flight, what it touches, and where branches overlap, marked as colliding (`!`) or as able to stand (`~`). `--watch` shows it again every two seconds; `--json` gives data.

<picture><source media="(prefers-color-scheme: dark)" srcset="img/inflight-dark.svg"><img alt="Real output of git quilt status when two branches change one function: the overlap is marked and named." src="img/inflight-light.svg" width="100%"></picture>

| | |
|---|---|
| Source | [`src/status.rs`](https://github.com/drksci/quilt/blob/main/src/status.rs) |
| Tests | [`test_cli_status.py`](https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_status.py) |
| Detail | [Usage: see what is in flight](usage.md#see-what-is-in-flight) |

## Survey

`git quilt survey` asks the repository's own history how much each rule would buy. Each commit is treated as one agent's change, and commits close together in time as if they had been in flight together. It reports collisions by file and by unit, under each [kind of file](layers/merging.md#kinds-of-file), and how often signatures change.

| | |
|---|---|
| Source | [`src/survey.rs`](https://github.com/drksci/quilt/blob/main/src/survey.rs) |
| Tests | [`test_cli_survey.py`](https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_survey.py) |
| Results | [Status: collisions in history](status.md#collisions-in-history) |

## Brief and init

`git quilt brief` prints a briefing for an agent from what the repository already has: rule files, tool directories, pipelines and check commands. It tells the agent to keep following them. `git quilt init` reports what quilt found in the repository and writes nothing.

<picture><source media="(prefers-color-scheme: dark)" srcset="img/init-dark.svg"><img alt="Real output of git quilt init: what quilt found in the repository. It writes nothing." src="img/init-light.svg" width="100%"></picture>

| | |
|---|---|
| Detail | [Usage: brief an agent, and look around](usage.md#brief-an-agent-and-look-around) |

## Tool server

`git quilt mcp` serves the same commands as tools over the Model Context Protocol, on stdio, for an agent that has no shell. It keeps no state: everything is read from and written to the repository's refs. An agent with a shell is given [llms.txt](llms.txt) instead.

| | |
|---|---|
| Source | [`src/mcp.rs`](https://github.com/drksci/quilt/blob/main/src/mcp.rs) |
| Tests | [`test_cli_mcp.py`](https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_mcp.py) |

<div class="pending"><b>To be written:</b> each tool's name and arguments, the JSON shape of <code>status --json</code>, and how <code>brief</code> finds rule files and check commands.</div>
