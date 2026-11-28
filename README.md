<div align="center">

<img src="docs/pages/logo.svg" width="56" alt="">

# quilt

**Many agents, one repository, no worktrees.**

Git subcommands for running coding agents side by side.

[![status: alpha](https://img.shields.io/badge/status-alpha-bc4c00)](https://drksci.github.io/quilt/status)
[![checks](https://github.com/drksci/quilt/actions/workflows/check.yml/badge.svg?branch=main)](https://github.com/drksci/quilt/actions/workflows/check.yml)
[![licence: MIT](https://img.shields.io/badge/licence-MIT-1a7f37)](LICENSE)

[Try it](#try-it) · [Why](#why) · [How it works](#how-it-works) · [Commands](#commands) · [Results](#results) · [Docs](https://drksci.github.io/quilt/usage)

<picture>
<source media="(prefers-color-scheme: dark) and (max-width: 640px)" srcset="docs/img/hero-tall-dark.svg">
<source media="(max-width: 640px)" srcset="docs/img/hero-tall-light.svg">
<source media="(prefers-color-scheme: dark)" srcset="docs/img/hero-dark.svg">
<img alt="One request to WordPress, split across four agents, on one console screen. Each agent works in a view of its own over the one repository. The change is laid out as patches, each agent fills its own, and each merges when done. Then the same request run both ways, with no model: 207 of 207 withheld tests pass with both, a git worktree each adds 414 MB and four set-ups, quilt adds 1 MB." src="docs/img/hero-light.svg" width="100%">
</picture>

</div>

## Try it

Paste this to your coding agent. Nothing to install.

```text
Use quilt for this repository: https://drksci.github.io/quilt/llms.txt
```

The agent reads that page and runs quilt itself through `npx`, which fetches a ready-built binary on first use. It needs `git`, `node` and `curl`. How well an agent does with only that page is [not verified](https://drksci.github.io/quilt/status#not-verified).

## Why

Four agents on one change get in each other's way. The usual fix is a `git worktree` each. That keeps them apart, and each one costs something.

| A worktree each | What it costs |
|---|---|
| A full copy, set up again | On WordPress, four agents added 341 to 583 MB over seven changes. quilt added 1 MB ([runs](https://drksci.github.io/quilt/status#wordpress-seven-real-changes-both-ways)) |
| Every agent adds a changelog line | A conflict in each file ([scenario 7a](https://drksci.github.io/quilt/scenarios#7a-every-agent-adds-a-changelog-line-two-add-a-dependency-line)) |
| A signature changes under a caller | Both merge, and the main line fails ([scenario 5](https://drksci.github.io/quilt/scenarios#5-an-agent-changes-a-signature-that-another-agents-branch-calls)) |

The WordPress figures are seven runs. The other two rows are single cases on a small test repository. No WordPress run shows them yet ([status](https://drksci.github.io/quilt/status#not-verified)).

## How it works

A request goes through seven steps. The four ideas below are the ones that matter most.

<picture>
<source media="(prefers-color-scheme: dark) and (max-width: 640px)" srcset="docs/img/flow-tall-dark.svg">
<source media="(max-width: 640px)" srcset="docs/img/flow-tall-light.svg">
<source media="(prefers-color-scheme: dark)" srcset="docs/img/flow-dark.svg">
<img alt="A request flows in seven steps: it arrives, the shared patches are outlined, each agent gets a view, each agent fills its patch, each fill merges with no checks, a signature change runs the checks and tells callers to update, and the plan merges as one change." src="docs/img/flow-light.svg" width="100%">
</picture>

### <picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/icons/branch-dark.svg"><img alt="" src="docs/img/icons/branch-light.svg" width="20" height="20" align="top"></picture> 1. A view each

An agent works in a view. A view is a thin layer over the one repository that holds only what that agent changed. The agent sees the whole repository at its usual path, on its own branch, with the installed dependencies already there. Nobody waits for an install.

On Linux the layer is an overlay mount. Elsewhere it is a clone or a copy. ([tests](https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_views.py))

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/topology-dark.svg"><img alt="quilt gives each of four agents a thin layer holding only what it changed. git worktree gives each agent a full copy." src="docs/img/topology-light.svg" width="100%"></picture>

### <picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/icons/hole-dark.svg"><img alt="" src="docs/img/icons/hole-light.svg" width="20" height="20" align="top"></picture> 2. Lay the change out first as patches

To test code that calls a service nobody has written, you mock the service. quilt does the same in the repository. The shared piece goes in first with its final signature and a stand-in body.

The WordPress request in the picture above is [one helper for stripping script tags](https://github.com/WordPress/wordpress-develop/commit/8c0adc93), used in six places:

```php
// src/wp-includes/script-loader.php, in the outline
function wp_remove_surrounding_empty_script_tags( $contents ) {
	// quilt:patch script.strip
	return $contents; // a stand-in, so everything that calls this already runs
}
```

This piece is a **patch**: a piece of the change, as in a patchwork quilt. It is not a diff file. The comment is how quilt follows it, so a rename or a move does not lose it. The other agents can call the helper from the first minute. One agent writes the real body and deletes the comment.

A patch can be any size ([tests](https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_patches.py)):

| Patch | Where the comment goes |
|---|---|
| A function or method | In its body or doc comment |
| A whole class | In the class's doc comment |
| A whole file | On its first line |
| A config or SQL block | On the line above it |

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/patches-dark.svg"><img alt="A file as four patches. Each is a function signature, a quilt:patch comment naming the branch that will fill it, and a stand-in body." src="docs/img/patches-light.svg" width="100%"></picture>

The commit that holds the patches is the outline. A plan names the outline's branch, the check command and who fills what:

```toml
name = "script-tags"                 # the branch that holds the outline
check = "vendor/bin/phpunit --group dependencies"

[[fill]]
branch = "helper"
patches = ["script.strip"]
run = "claude -p 'Fill in wp_remove_surrounding_empty_script_tags. Keep its signature.'"

[[fill]]
branch = "widgets"
run = "claude -p 'Use the helper in the archives and categories widgets.'"
```

`git quilt plan script-tags.toml` checks the outline, starts every fill at once in a view of its own, and merges each as it finishes.

### <picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/icons/join-dark.svg"><img alt="" src="docs/img/icons/join-light.svg" width="20" height="20" align="top"></picture> 3. Merge as work finishes

Filling a body cannot break anyone, so it merges at once. Changing a signature can break a caller, so the check command runs first. Any branch that calls the changed function is told what changed, and its agent updates it. A branch cannot merge with a patch still open, and the main line never carries a stand-in. ([tests](https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_merge.py))

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/bodies-dark.svg"><img alt="A branch that only fills a body merges into the main line at once, with no checks, because no signature changed." src="docs/img/bodies-light.svg" width="100%"></picture>

When no patch is open, the plan's branch merges into the main line as one change.

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/done-dark.svg"><img alt="With no patch open, the plan branch merges into the main line as one change. The functions are filled, and no quilt:patch comment or stand-in reaches the main line." src="docs/img/done-light.svg" width="100%"></picture>

When a patch's function is renamed or moved, the marker goes with it, and `git quilt status` still lists it.

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/tracked-dark.svg"><img alt="One patch before and after its function is renamed and moved to another file. The quilt:patch comment moves with it, so it is still tracked." src="docs/img/tracked-light.svg" width="100%"></picture>

### <picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/icons/check-dark.svg"><img alt="" src="docs/img/icons/check-light.svg" width="20" height="20" align="top"></picture> 4. Tests that do not collide

Two agents running one test suite fight over a port. In quilt, every command in a view gets a localhost of its own and keeps the outside network. `git quilt alone -- COMMAND` also cuts the outside network. Every check quilt runs is run this way. Where the machine cannot make the namespaces, quilt runs the command as before and says so once. ([tests](https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_alone.py))

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/ports-dark.svg"><img alt="With a worktree each, two agents share one port and the second run waits or fails. With quilt each command has a localhost of its own." src="docs/img/ports-light.svg" width="100%"></picture>

It has not yet been shown in a run with real agents ([status](https://drksci.github.io/quilt/status#private-ports-in-a-view-measured)).

## Commands

The loop is `run` (or `switch`), `status` and `merge`. A planned change adds `plan`. Everything else is optional. [Usage](https://drksci.github.io/quilt/usage) shows each command with its output.

| Command | What it does |
|---|---|
| `git quilt run BRANCH -- COMMAND` | Runs a command or an agent on a branch, in that branch's view. `--merge` merges when it succeeds |
| `git quilt switch BRANCH` | Opens a shell on a branch, made if new |
| `git quilt status` | Shows branches in flight, what each changes, overlaps, patches and locks |
| `git quilt merge BRANCH` | Merges a branch. Runs the check first if a signature changed |
| `git quilt plan FILE` | Checks the outline, fills the patches in parallel, merges each as it finishes |
| `git quilt alone -- COMMAND` | Runs a command with a localhost of its own and no outside network |
| `git quilt assign`, `lock`, `locks`, `unlock` | Give a function or file to one branch, or keep every branch from changing it |
| `git quilt pin`, `hook` | Assign to a branch the functions its files have just changed |
| `git quilt clean BRANCH` | Deletes a view and leaves the branch |
| `git quilt init`, `brief`, `survey`, `units` | Report what quilt finds: in the repository, as a briefing for an agent, in its history, and in one file |
| `git quilt mcp` | Serves these as tools over the Model Context Protocol |

## You will not notice it

### <picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/icons/info-dark.svg"><img alt="" src="docs/img/icons/info-light.svg" width="20" height="20" align="top"></picture> What quilt adds

quilt adds nothing to the repository and changes nothing about how an agent uses Git.

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/quiet-dark.svg"><img alt="quilt adds no file, hook or service to the repository. Its state is in refs/quilt and .git/quilt inside .git. Its branches and merges are ordinary Git." src="docs/img/quiet-light.svg" width="100%"></picture>

- **Agents use Git as usual.** Inside a view an agent edits, commits and pushes as it always does. ([tests](https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_merge.py))
- **Your checkout is left alone.** While agents work, the main checkout is not switched or written to. ([tests](https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_views.py))
- **Work is not lost.** When a command in a view ends, what it wrote is committed to its branch. If the agent or quilt is killed, the next command on that branch saves it. ([scenario 11](https://drksci.github.io/quilt/scenarios))
- **It cleans up.** A merged branch's view is removed. ([tests](https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_merge.py))
- **A refusal says what to do next.** It names the command that fixes it.

## Against a worktree each

Twenty-five cases of parallel work, each run both ways, are on the [Scenarios page](https://drksci.github.io/quilt/scenarios). quilt handles 13 and flags 9 early. Two behave as in Git. One is not handled: a formatter run over files others are editing. The cases met most often:

| When | git worktree | quilt |
|---|---|---|
| Agents start | A full copy each, installed again | A thin view each |
| An agent needs code another is still writing | It waits, or guesses the shape | The stand-in is already there |
| Two agents fill the same patch | Conflict at the second merge | Shown by `git quilt status` while they work |
| Every agent adds a changelog line | Conflict at merge | Every line kept |
| A signature changes under a caller | Merges cleanly, main line breaks | Checks run first, caller is told |
| An agent says done and leaves the stand-in | It merges and ships | Merge refused until it is filled |
| Two agents run the tests at once | They share one port | Each has its own localhost |

## Results

Seven real changes from WordPress's history, three of them security fixes. Each is split four ways and run with both tools. No model is involved. The change's own diff stands in for the agents, so this measures the tools.

| Change | Withheld tests passing, both tools | Disk, worktrees | Disk, quilt | Time, worktrees | Time, quilt |
|---|---|---|---|---|---|
| [one careful helper for stripping script tags](https://github.com/WordPress/wordpress-develop/commit/8c0adc93) | 207 of 207 | 414 MB | 1 MB | 4.0 s | 2.8 s |
| [three gaps in the Secrets API](https://github.com/WordPress/wordpress-develop/commit/9f50c08c) | 63 of 63 | 583 MB | 1 MB | 5.4 s | 5.4 s |
| [bcrypt for passwords, BLAKE2b for keys](https://github.com/WordPress/wordpress-develop/commit/f444639e) | 195 of 195 | 490 MB | 1 MB | 5.9 s | 2.7 s |
| [one public answer to 'does this theme have a theme.json'](https://github.com/WordPress/wordpress-develop/commit/6a9e92dc) | 20 of 20 | 341 MB | 1 MB | 6.6 s | 2.2 s |
| [abilities declare the capabilities they need](https://github.com/WordPress/wordpress-develop/commit/1881d63d) | 180 of 180 | 543 MB | 1 MB | 6.3 s | 3.0 s |
| [unicode email addresses](https://github.com/WordPress/wordpress-develop/commit/2001ef14) | 300 of 300 | 524 MB | 1 MB | 5.5 s | 3.1 s |
| [revisions and autosaves for templates in the REST API](https://github.com/WordPress/wordpress-develop/commit/1f51e1f4) | 22 of 22 | 414 MB | 1 MB | 5.2 s | 2.6 s |

Both tools accepted every merge. Most of the worktree time is setting up four copies. ([figures and method](https://drksci.github.io/quilt/status#wordpress-seven-real-changes-both-ways))

No run with real agents on WordPress has been counted yet, so nothing here compares agent cost or time. Twelve more tasks, from click, attrs, commander.js, cobra, ripgrep, bat, jq, yt-dlp, black and Git, are checked. No agent has run them ([method](https://drksci.github.io/quilt/benchmarks)).

## Status

Alpha. The [latest release](https://github.com/drksci/quilt/releases/latest) has binaries for Linux and macOS, on x86-64 and ARM. The [smoke workflow](https://github.com/drksci/quilt/actions/runs/46157197596) ran version 0.1.1 on each: the `npx` line, the install script, and a branch worked on in a view and merged. The tests pass on Linux and macOS in CI. The overlay view is Linux only. On macOS a view is a clone or a copy, and nobody has used it on a Mac yet. quilt is written in Rust. [Status](https://drksci.github.io/quilt/status) lists what is built, measured and not verified.

[Usage](https://drksci.github.io/quilt/usage) · [How it works](https://drksci.github.io/quilt/design) · [Scenarios](https://drksci.github.io/quilt/scenarios) · [Benchmarks](https://drksci.github.io/quilt/benchmarks) · [Contributing](CONTRIBUTING.md) · [MIT licence](LICENSE)
