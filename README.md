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

The agent reads that page and runs quilt itself through `npx`, which fetches a ready-built binary on first use. It needs `git`, `node` and `curl`. How well an agent does with only that page is [not verified](https://drksci.github.io/quilt/status#not-verified).

## Why

Give four agents one change and they get in each other's way. The usual fix is a `git worktree` each. That keeps them apart, and it costs something at every step:

| With a worktree each | Seen in |
|---|---|
| Every agent gets a full copy and sets it up again | WordPress, four agents: 341 to 583 MB over seven changes, against 1 MB ([runs](https://drksci.github.io/quilt/status#wordpress-seven-real-changes-both-ways)) |
| Every agent adds a changelog line, and the lines collide | Conflict in each file ([scenario 7a](https://drksci.github.io/quilt/scenarios#7a-every-agent-adds-a-changelog-line-two-add-a-dependency-line)) |
| A signature change merges cleanly and breaks its callers | Both merge, and the main line fails ([scenario 5](https://drksci.github.io/quilt/scenarios#5-an-agent-changes-a-signature-that-another-agents-branch-calls)) |

The WordPress row is seven runs. The other two are single cases on a small throwaway repository, and none of the seven WordPress changes collided or broke a caller when split by file, so no WordPress run shows them yet ([status](https://drksci.github.io/quilt/status#not-verified)).

quilt keeps the one repository and addresses each of these.

## How it works

Four ideas. Each is useful alone, and each builds on the one before.

### 1. One repository, a view each

An agent works in a view: a thin layer over the one repository that holds only what that agent changed. The agent sees the whole repository at its usual path, on its own branch, with the installed dependencies already there, so nobody waits for an install. On Linux the layer is an overlay mount; elsewhere it is a clone or a copy ([tests](https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_views.py)).

### 2. The change is laid out before anyone starts

You already do this in tests. To test code that calls a service nobody has written yet, you mock it: agree the interface, fake the body, build against it. quilt does that in the repository.

Take the request in the picture above, a real one from [WordPress](https://github.com/WordPress/wordpress-develop/commit/8c0adc93): one careful helper for stripping script tags, used in six places. Laid out for quilt, the helper goes in first with its final shape and a stand-in body:

```php
// src/wp-includes/script-loader.php, in the outline
function wp_remove_surrounding_empty_script_tags( $contents ) {
	// quilt:patch script.strip
	return $contents; // a stand-in, so everything that calls this already runs
}
```

quilt calls that piece a patch, as in a patchwork quilt (not a diff file). Whoever plans the work writes it, usually the agent you asked. The comment is how it follows the piece, so a rename or a move does not lose it. The other three agents can call the helper from the first minute, and one agent writes the real body and deletes the comment.

The commit that holds the patches is the outline. A plan names the outline's branch, the check command, and who fills what:

```toml
name = "script-tags"                 # the branch that holds the outline
check = "vendor/bin/phpunit --group dependencies"   # run on the outline, on a merge that changes a signature, and on the plan's own merge

[[fill]]
branch = "helper"
patches = ["script.strip"]
run = "claude -p 'Fill in wp_remove_surrounding_empty_script_tags. Keep its signature.'"

[[fill]]
branch = "widgets"
run = "claude -p 'Use the helper in the archives and categories widgets.'"
```

`git quilt plan script-tags.toml` checks the outline, starts every fill at once in a view of its own, and merges each as it finishes.

A patch is whatever size the work is ([tests](https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_patches.py)):

| Patch | Where the comment goes | quilt reports it as |
|---|---|---|
| A function or method | in its body or doc comment | `src/wp-includes/script-loader.php::wp_remove_surrounding_empty_script_tags` |
| A whole class | in the class's doc comment | `app/cache.py::Cache` |
| A whole file | on its first line | `docs/caching.md:1` |
| A config or SQL block | on the line above it | `deploy/config.yaml:1` |

### 3. Work merges as it finishes, and the main line is guarded

quilt reads what a branch changed. Filling in a body cannot break anyone, so it merges at once. Changing a signature (a name, its parameters) can, so the plan's check runs first, and any agent whose branch calls it is told what changed and updates ([tests](https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_merge.py)). A branch cannot merge with its own patch still open, and the main line never carries a stand-in.

The refusal, as run on a small throwaway repository, is [scenario 5](https://drksci.github.io/quilt/scenarios#5-an-agent-changes-a-signature-that-another-agents-branch-calls).

### 4. Tests that do not collide

Two agents running the same test suite fight over the same port. `git quilt alone -- pytest` runs a command with a localhost of its own, and every check quilt runs is run that way. Two test runs started together under `git quilt alone` each get their own port, which [the tests](https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_alone.py) check. The hand-timed run behind the earlier figures was on a Python project, and has not been repeated on WordPress or shown in a run with agents ([status](https://drksci.github.io/quilt/status#private-ports-in-a-view-measured)).

## You will not notice it

quilt adds nothing to the repository and changes nothing about how an agent uses Git.

- **quilt adds nothing to the repository.** No config file, no hooks, no service in the background. Its state lives inside `.git`. A plan file is yours to keep or throw away, and a patch comment is gone by the time its work merges ([design](https://drksci.github.io/quilt/design)).
- **Agents use Git as they always do.** Inside a view an agent edits, commits and pushes as usual. Each branch is an ordinary branch and each merge an ordinary merge commit ([tests](https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_merge.py)).
- **Your checkout is left alone.** While agents work, the main checkout is not switched and not written to ([tests](https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_views.py)).
- **Work is not lost.** When a command in a view ends, what it wrote is committed to its branch. If the agent, or quilt itself, is killed half-way, the next command on that branch saves it ([scenario 11](https://drksci.github.io/quilt/scenarios), [test](https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_views.py)).
- **It cleans up after itself.** A merged branch's view is removed ([tests](https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_merge.py)).
- **Refusals say what to do next.** Each one names the command that fixes it, so the agent can carry on without you.

## Commands

The loop is `run` (or `switch`), `status` and `merge`. A planned change adds `plan`. Everything else is optional. [Usage](https://drksci.github.io/quilt/usage) has each command with its output.

| Command | What it does |
|---|---|
| `git quilt run BRANCH -- COMMAND` | Runs a command or an agent on a branch, in that branch's view. `--merge` merges when it succeeds |
| `git quilt switch BRANCH` | Opens a shell on a branch, made if new |
| `git quilt status` | Shows branches in flight, what each changes, overlaps, patches and locks |
| `git quilt merge BRANCH` | Merges a branch, running the check first if a signature changed |
| `git quilt plan FILE` | Checks the outline, fills the patches in parallel, merges each as it finishes |
| `git quilt alone -- COMMAND` | Runs a command with a localhost of its own and no outside network |
| `git quilt assign`, `lock`, `locks`, `unlock` | Give a function or file to one branch, or keep every branch from changing it |
| `git quilt pin`, `hook` | Assign to a branch the functions its files have just changed, from a shell or an agent's tool hook |
| `git quilt clean BRANCH` | Deletes a view and leaves the branch |
| `git quilt init`, `brief`, `survey`, `units` | Report what quilt finds: in the repository, as a briefing for an agent, in its history, and in one file |
| `git quilt mcp` | Serves these as tools over the Model Context Protocol |

## Against a worktree each

Twenty-five cases of parallel work, each run both ways with the real output, are on the [Scenarios](https://drksci.github.io/quilt/scenarios) page. quilt handles 13 and flags 9 early. Two behave as in Git and one, a formatter run over files others are editing, is not handled; the page says which. The ones met most often:

| When | git worktree | quilt |
|---|---|---|
| Agents start | A full copy each, installed again | A thin view each |
| An agent needs code another is still writing | It waits, or guesses the shape | The stand-in is already there |
| Two agents fill the same patch | Conflict at the second merge | Shown by `git quilt status` while they work |
| Every agent adds a changelog line | Conflict at merge | Every line kept |
| A signature changes under a caller | Merges cleanly, main line breaks | Checks run first, caller is told |
| An agent says done and leaves the stand-in | It merges and ships | Merge refused until it is filled |
| Two agents run the tests at once | They share one port | `git quilt alone` gives each its own |

## Results

Seven real changes from WordPress's history, three of them security fixes, each split four ways and run with both tools. No model is involved: the change's own diff stands in for the agents, so this measures the tools and nothing else.

| Change | Withheld tests passing, both tools | Disk, worktrees | Disk, quilt | Time, worktrees | Time, quilt |
|---|---|---|---|---|---|
| [one careful helper for stripping script tags](https://github.com/WordPress/wordpress-develop/commit/8c0adc93) | 207 of 207 | 414 MB | 1 MB | 4.0 s | 2.8 s |
| [three gaps in the Secrets API](https://github.com/WordPress/wordpress-develop/commit/9f50c08c) | 63 of 63 | 583 MB | 1 MB | 5.4 s | 5.4 s |
| [bcrypt for passwords, BLAKE2b for keys](https://github.com/WordPress/wordpress-develop/commit/f444639e) | 195 of 195 | 490 MB | 1 MB | 5.9 s | 2.7 s |
| [one public answer to 'does this theme have a theme.json'](https://github.com/WordPress/wordpress-develop/commit/6a9e92dc) | 20 of 20 | 341 MB | 1 MB | 6.6 s | 2.2 s |
| [abilities declare the capabilities they need](https://github.com/WordPress/wordpress-develop/commit/1881d63d) | 180 of 180 | 543 MB | 1 MB | 6.3 s | 3.0 s |
| [unicode email addresses](https://github.com/WordPress/wordpress-develop/commit/2001ef14) | 300 of 300 | 524 MB | 1 MB | 5.5 s | 3.1 s |
| [revisions and autosaves for templates in the REST API](https://github.com/WordPress/wordpress-develop/commit/1f51e1f4) | 22 of 22 | 414 MB | 1 MB | 5.2 s | 2.6 s |

Every merge was accepted by both. The worktree time is mostly setting up four copies ([figures and method](https://drksci.github.io/quilt/status#wordpress-seven-real-changes-both-ways)).

No run with real agents on WordPress has been counted yet. One was tried on the script-tag change and set aside, because the benchmark was at fault twice ([status](https://drksci.github.io/quilt/status#wordpress-seven-real-changes-both-ways)). Until one is repeated, nothing here says how quilt compares with worktrees on agent cost or time.

Twelve more tasks, from the history of click, attrs, commander.js, cobra, ripgrep, bat, jq, yt-dlp, black and Git itself, are checked (each one's own tests fail before the change and pass after) and no agent has run them yet ([method](https://drksci.github.io/quilt/benchmarks)).

## Status

Alpha. The [latest release](https://github.com/drksci/quilt/releases/latest) has ready-built binaries for Linux and macOS, on x86-64 and ARM. Each was run by the [smoke workflow](https://github.com/drksci/quilt/actions/runs/46157197596) on version 0.1.1: the `npx` line, the install script, and a branch worked on in a view and merged. The tests pass on Linux and macOS in CI. The thin overlay view is Linux only: on macOS a view is a clone or a copy, the overlay tests are skipped there, and nobody has used it on a Mac yet. quilt is written in Rust. [Status](https://drksci.github.io/quilt/status) lists what is built, what is measured and what is not verified.

[Usage](https://drksci.github.io/quilt/usage) · [How it works](https://drksci.github.io/quilt/design) · [Scenarios](https://drksci.github.io/quilt/scenarios) · [Benchmarks](https://drksci.github.io/quilt/benchmarks) · [Contributing](CONTRIBUTING.md) · [MIT licence](LICENSE)
