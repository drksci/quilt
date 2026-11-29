# Introduction

What quilt is, the ideas every part of it rests on, and how the rest of these pages are laid out. For a developer who knows Git and has run more than one coding agent at a time.

## What quilt is

quilt is a set of Git subcommands, `git quilt …`, for running several coding agents on one repository at the same time. Each agent works on an ordinary Git branch, in a **view** of the repository that holds only what that agent changed, with the installed dependencies already there. When an agent finishes, its branch is merged by a rule that knows which changes can break another agent's work and which cannot.

<picture><source media="(prefers-color-scheme: dark)" srcset="img/topology-dark.svg"><img alt="quilt keeps one repository and gives each of four agents a thin layer holding only what it changed. git worktree gives each agent a full copy, including its installed dependencies." src="img/topology-light.svg" width="100%"></picture>

The usual alternative is `git worktree add` once per agent. That gives each agent a full checkout and its own install of the dependencies: 341 to 583 MB for four agents on each of seven WordPress changes, against 1 MB with quilt ([the runs](status.md#wordpress-seven-real-changes-both-ways)).

## The problem it solves

Agents that share one checkout overwrite each other's files. A worktree each keeps them apart, and costs something at every step:

| Step | With a worktree each | Where it is shown |
|---|---|---|
| Starting | A full copy and a fresh install per agent | [Benchmarks](benchmarks.md) |
| Working | An agent that needs code another is still writing waits, or guesses its shape | [Scenario 1](scenarios.md#1-two-agents-fill-the-same-patch) |
| Testing | Two test runs that bind one port, or write one file outside the repository, fight | [Ports](examples/ports.md) |
| Merging | Every agent that adds a changelog line conflicts with every other | [Changelog](examples/changelog.md) |
| After merging | A signature change merges cleanly and leaves its callers broken | [Signature](examples/signature.md) |

## Philosophy

These hold for every part of quilt. Each [layer](layers/README.md) page repeats the ones it leans on and adds its own.

1. **The outcome, with less overhead than a worktree each.** The aim is several agents' work merged and passing, at less cost in disk, set-up time and conflicts. Determinism is not an aim for its own sake.
2. **Plain code where it must never be wrong; judgement where it is a matter of judgement.** What merges, what the main line holds and what is reported as done are decided by code with tests. How a request splits into parts, what a stand-in should return and how to settle a conflict are left to the person or the agent.
3. **Derive, do not hand-write.** There is no per-language code. What counts as a function comes from one rule applied to every tree-sitter grammar; the check command comes from the repository itself.
4. **A coarse fallback that is correct, refined only on evidence.** Every capability works at a coarse level first (a whole file, a plain copy, Git's own merge, a full check). A finer level is built only after a measurement shows the coarse one is the bottleneck, and the measurement is recorded in [Status](status.md).
5. **Leave nothing behind.** quilt adds no file, hook, setting or service to the repository. Its branches and merges are ordinary Git; its own state is a few refs under `refs/quilt/` and a cache under `.git/quilt/`.
6. **Every refusal says what to do next,** with the exact command.

## Paradigms

quilt borrows four well-known ideas. Each part of it is one of these applied to a repository.

### Snapshot isolation, from databases

A database lets many transactions run at once. Each reads and writes its own snapshot, and a commit succeeds if nothing it relied on changed underneath it. quilt maps that onto Git:

| Database | quilt |
|---|---|
| Committed state | The main line: the branch the main checkout is on |
| Transaction | A branch |
| Snapshot | A view |
| Commit | `git quilt merge` |
| First committer wins | The first branch to merge wins; a later one that truly conflicts updates itself |
| Row | A unit: a function, method or class |
| Schema | The signatures functions show each other |
| Constraint | A lock held by a person |

### Copy-on-write

A view shares every file with the main checkout until an agent writes one. On Linux it is an overlay mount; elsewhere a copy-on-write clone or a plain copy. See [Workspace](layers/workspace.md).

### Contracts first, as with a mock in a test

The piece of a change that several agents depend on goes in first, with its final signature and a stand-in body that already works for the examples in its doc comment. That is a **patch**. Everyone builds against it at once, and one agent writes the real body. See [Coordination](layers/coordination.md).

### Optimistic concurrency

Nothing stops an agent from writing. Overlaps are reported while agents work (`git quilt status`) and settled when a branch merges. The rule at merge depends on the kind of change: a body merges at once, a signature is checked first, a list is merged as the union of both sides. See [Merging](layers/merging.md).

## Where to go next

<div class="card-grid">
<a href="#/vocabulary"><b>Vocabulary</b><span>Every term, in Git's words first. Read it when a word on another page is new.</span></a>
<a href="#/usage"><b>Usage</b><span>Install, a first run, and each command with its real output.</span></a>
<a href="#/examples/README"><b>Use cases</b><span>Four real runs, told from the request to the merge.</span></a>
<a href="#/layers/README"><b>Architecture</b><span>Every part of quilt, layer by layer, simplest first.</span></a>
<a href="#/rules"><b>Rules</b><span>The exact rules, in the order a branch meets them.</span></a>
<a href="#/status"><b>Status</b><span>What is built, what is measured, and what is not verified.</span></a>
</div>
