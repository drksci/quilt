<div align="center">

<img src="docs/pages/logo.svg" width="56" alt="">

# quilt

**Many agents, one repository, no worktrees.**

<p align="center">
  <a href="https://drksci.com"><picture><source media="(prefers-color-scheme: dark)" srcset="https://drksci.com/badge/by-drksci-dark.svg"><img src="https://drksci.com/badge/by-drksci.svg" alt="by drksci" height="20"></picture></a>
  &nbsp;<a href="https://drksci.com/quilt"><b>Read the write-up on drksci.com</b></a>
</p>

[![status: alpha](https://img.shields.io/badge/status-alpha-bc4c00)](https://drksci.github.io/quilt/status)
[![checks](https://github.com/drksci/quilt/actions/workflows/check.yml/badge.svg?branch=main)](https://github.com/drksci/quilt/actions/workflows/check.yml)
[![licence: MIT](https://img.shields.io/badge/licence-MIT-1a7f37)](LICENSE)

<picture>
<source media="(prefers-color-scheme: dark) and (max-width: 640px)" srcset="docs/img/hero-tall-dark.svg">
<source media="(max-width: 640px)" srcset="docs/img/hero-tall-light.svg">
<source media="(prefers-color-scheme: dark)" srcset="docs/img/hero-dark.svg">
<img alt="One request to WordPress, split across four agents, on one console screen. Each agent works in a view of its own over the one repository. The change is laid out as patches, each agent fills its own, and each merges when done. Then the same request run both ways, with no model: 207 of 207 withheld tests pass with both, a git worktree each adds 414 MB and four set-ups, quilt adds 1 MB." src="docs/img/hero-light.svg" width="100%">
</picture>

</div>

## Try it

Paste this to your coding agent:

```text
Use quilt for this repository: https://drksci.github.io/quilt/llms.txt
```

The agent runs quilt through `npx`. It needs `git`, `node` and `curl`.

## Why

Agents that share one checkout overwrite each other. A `git worktree` each fixes that, but every worktree is a full copy with its own install. On WordPress, four worktrees added 341 to 583 MB. quilt added 1 MB.

## How it works

### 1. A view each

Each agent works on its own branch in a view: a thin layer over the one repository that holds only what that agent changed. Installed dependencies are already there.

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/topology-dark.svg"><img alt="quilt gives each of four agents a thin layer holding only what it changed. git worktree gives each agent a full copy." src="docs/img/topology-light.svg" width="100%"></picture>

### 2. Patches

The shared piece of a change goes in first, with its final signature and a stand-in body. This is a patch. The other agents call it from the start, and one agent writes the real body.

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/patches-dark.svg"><img alt="A file as four patches. Each is a function signature, a quilt:patch comment naming the branch that will fill it, and a stand-in body." src="docs/img/patches-light.svg" width="100%"></picture>

```php
function wp_remove_surrounding_empty_script_tags( $contents ) {
	// quilt:patch script.strip
	return $contents; // stand-in
}
```

### 3. Merge as work finishes

A branch that only fills a body merges at once. A branch that changes a signature runs the check first, and the branches that call it are told to update.

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/bodies-dark.svg"><img alt="A branch that only fills a body merges into the main line at once, with no checks, because no signature changed." src="docs/img/bodies-light.svg" width="100%"></picture>

### 4. Tests that do not collide

Each command in a view has its own localhost, so two test runs cannot fight over a port.

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/ports-dark.svg"><img alt="With a worktree each, two agents share one port and the second run waits or fails. With quilt each command has a localhost of its own." src="docs/img/ports-light.svg" width="100%"></picture>

## Nothing added

quilt adds no file, hook or service to the repository. Its state is in `.git`, and its branches and merges are ordinary Git.

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/img/quiet-dark.svg"><img alt="quilt adds no file, hook or service to the repository. Its state is in refs/quilt and .git/quilt inside .git. Its branches and merges are ordinary Git." src="docs/img/quiet-light.svg" width="100%"></picture>

## Commands

| Command | Does |
|---|---|
| `git quilt run BRANCH -- COMMAND` | Runs a command or an agent in a branch's view |
| `git quilt status` | Shows what each branch changes, and where they overlap |
| `git quilt merge BRANCH` | Merges a branch, checking first if a signature changed |
| `git quilt plan FILE` | Runs a plan: outline, parallel fills, merges |

[All commands](https://drksci.github.io/quilt/usage) · [How it works](https://drksci.github.io/quilt/design) · [Scenarios](https://drksci.github.io/quilt/scenarios)

## Results

Seven WordPress changes, each split four ways. A script applies each part, so no model is involved. Both tools passed every withheld test.

| Change | Disk, worktrees | Disk, quilt | Time, worktrees | Time, quilt |
|---|---|---|---|---|
| Script-tag helper | 414 MB | 1 MB | 4.0 s | 2.8 s |
| Secrets API | 583 MB | 1 MB | 5.4 s | 5.4 s |
| Password hashing | 490 MB | 1 MB | 5.9 s | 2.7 s |
| theme.json check | 341 MB | 1 MB | 6.6 s | 2.2 s |
| Ability capabilities | 543 MB | 1 MB | 6.3 s | 3.0 s |
| Unicode email | 524 MB | 1 MB | 5.5 s | 3.1 s |
| Template revisions | 414 MB | 1 MB | 5.2 s | 2.6 s |

No run with real agents has been counted yet. [Method and sources](https://drksci.github.io/quilt/status#wordpress-seven-real-changes-both-ways)

## Status

Alpha. Binaries for Linux and macOS (x86-64 and ARM). The overlay view is Linux only. [Status](https://drksci.github.io/quilt/status) lists what is built and what is not verified.

[Contributing](CONTRIBUTING.md) · [MIT licence](LICENSE)

## Support

quilt has measured seven WordPress changes with no model in the loop. The goal now is real agents on the same seven, more than once each, and the same run on a Mac. Agents bill by the token and Macs bill by the Mac, so every beer helps.

<p><a href="https://ko-fi.com/Z6F22BJVPR"><picture><source media="(prefers-color-scheme: dark)" srcset="https://drksci.com/badge/shout-a-beer-dark.svg"><img src="https://drksci.com/badge/shout-a-beer.svg" alt="Shout a beer on Ko-fi" height="20"></picture></a></p>
