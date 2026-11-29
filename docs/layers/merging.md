<div class="trail"><a href="#/">quilt</a><span><a href="#/layers/README">Layers</a></span><span>3 · Merging</span></div>

# Merging

What reaches the main line, and when. A branch merges onto the main line as it is now, without touching any checkout. The kind of change decides what happens: a body merges at once, a signature is checked first, a list keeps both sides. Built on [Workspace](layers/workspace.md).

<picture><source media="(prefers-color-scheme: dark)" srcset="img/bodies-dark.svg"><img alt="A branch that only fills a body merges into the main line at once, with no checks, because no signature changed." src="img/bodies-light.svg" width="100%"></picture>

## Philosophy

From the [root](intro.md#philosophy):

- **Plain code where it must never be wrong.** What merges and what the main line holds are decided by code with tests, never by an agent.
- **A coarse fallback that is correct.** Git's own three-way merge settles most of it; quilt's rules sit on top.

Added here:

- **A body is the only thing in a function that no other code can depend on.** So a change to a body merges at once, and a change to a signature runs the check first.
- **The check is not a test-first gate.** quilt does not ask for tests to be written first, or at all. It runs the repository's own check where a merge could break someone else's work.
- **The first to merge wins.** A later branch that truly conflicts is told to update itself in its own view.

## Paradigms

- **Commit in snapshot isolation.** The merge is made on the current head, checked in a fresh view, and the main line is moved only if it still points where it did.
- **Merge drivers by kind of file**, as `.gitattributes` allows in Git, chosen here by quilt from the file's syntax.

## The merge

`git quilt merge BRANCH` merges a branch into the branch it started from, or the main line.

```console
$ git quilt merge fix-login
Merged 'fix-login' into main as aebde34b. No tests needed: no signature changed.
```

A branch cannot merge with its own patch still open, cannot remove another branch's patch marker, and cannot change something a person locked. The main line never carries an open patch.

| | |
|---|---|
| Source | [`src/merge.rs`](https://github.com/drksci/quilt/blob/main/src/merge.rs) |
| Tests | [`test_cli_merge.py`](https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_merge.py) |
| Detail | [Rules: merging](rules.md#merging), [Usage: merge a branch](usage.md#merge-a-branch) |

## The check

The check is the repository's own test command. quilt finds it in the repository: an executable `check` or `test` script, a `check` or `test` target in the Makefile, or a command quoted in a rule file. `--check COMMAND` names one, `--always` runs it even if no signature changed and `--no-check` skips it.

It runs only where a merge changes or removes a signature, and it runs on the merged result, in a fresh view, with private ports. If it fails, nothing is merged and the branch is told how to update.

<picture><source media="(prefers-color-scheme: dark)" srcset="img/breaks-dark.svg"><img alt="One agent changes a signature and another still calls the old one. With a worktree each, both merge and the main line fails. With quilt the checks run first, the other agent is out of date, updates, and merges." src="img/breaks-light.svg" width="100%"></picture>

| | |
|---|---|
| Use case | [Signature](examples/signature.md) |

## Kinds of file

Most clashes in real history are not on code, so each kind of file has its own rule.

| Kind | Examples | Rule |
|---|---|---|
| `code` | A function, method or class | Two changes to one unit collide |
| `list` | A changelog, a manifest, an import block | Entries commute: merged as the union of both sides |
| `derived` | A lockfile, generated code | Never merged; regenerated |
| `opaque` | A binary, a very large file | Two changes collide |

On the history of a Python project and of ripgrep, these rules cut collisions between files by 77% and 90%, against 8% for locks on units alone ([Rules: kinds of file](rules.md#kinds-of-file)). Merge applies the list rule to whole files today; regenerating a derived file is not built.

| | |
|---|---|
| Use case | [Changelog](examples/changelog.md) |

<div class="pending"><b>To be written:</b> the merge step by step (merge-tree, the fresh view, the compare-and-swap of the ref), what "out of date" means precisely, and how many times a fill is sent back.</div>
