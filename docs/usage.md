# Usage

quilt is a set of Git subcommands that lets several coding agents work on one repository at the same time. Each agent works on its own branch, in a view: a private layer over the repository that holds only what that agent changes, with the installed dependencies already there. An agent is given [llms.txt](llms.txt) instead of this page.

## Install

quilt needs Git and [uv](https://docs.astral.sh/uv/).

```bash
uv tool install git+https://github.com/drksci/quilt
```

Or run it without installing, with `uvx --from git+https://github.com/drksci/quilt git-quilt` in place of `git quilt`.

## A first run

In any repository, on its main branch, run a command on a new branch. Here the command appends a line to a file. In practice it is an agent.

```console
$ git quilt run fix-login -- sh -c "echo '# note' >> helpers.py"
$ git quilt status
main  ad16e015
└─ fix-login  1 edit, 1 file, idle 0 s, overlay view
       list    helpers.py::<top>

no two branches change the same file or function
$ git quilt merge fix-login
Merged 'fix-login' into main as a623cb2f. No tests needed: no signature changed.
```

The branch is made if it is new. When the command ends, quilt commits whatever it left to that branch. Merging brings the branch into the main line and removes its view. It runs the repository's check command first only when a function's signature changed.

Start an agent the same way, and as many as are wanted at once, each on its own branch and at the same path:

```bash
git quilt run fix-login -- claude        # an agent on its own branch
git quilt run add-search -- codex        # another, at the same time
git quilt switch fix-login               # or a shell on a branch
```

The agent edits files and uses `git` as it normally would.

## Plan a change

A plan lays a change out as patches. A patch is a function with its final signature and a stand-in body, marked with a `quilt:patch` comment, and each is one agent's task. Here a patch is a piece of the change, as in a patchwork quilt, not a diff file.

```toml
name = "search"                          # the plan's branch
declare = "sh plans/declare-search.sh"   # adds the functions as patches
check = "pytest -q"                      # the check command, run where a signature changed

[[fill]]
branch = "search-index"
patches = ["search.index"]               # the patches this branch fills
run = "claude -p 'Fill in build_index in src/search.py. {note}'"

[[fill]]
branch = "search-query"
patches = ["search.query"]
run = "claude -p 'Fill in query in src/search.py. {note}'"
```

A patch is marked by `quilt:patch ID` (or `quilt:patch ID for BRANCH`, with `generated` last for a stand-in written by an outline step) in a comment inside its function, in any language. Quilt finds it by searching the text, so the patch stays tracked when its function is renamed, moved to another file or given a new signature. Filling a patch means replacing the stand-in body and deleting the marker line. A branch cannot merge while a patch assigned to it still has its marker, and a branch that removes another branch's marker is refused. The older `holes = ["PATH::NAME"]` key still works, and the plan fails after `declare` if a listed ID has no marker.

```bash
git quilt plan search.toml
```

Each fill is assigned its patches, runs on its own branch at the same time as the others, and merges into the plan's branch. The plan's branch merges into the main line once no patch is open: the main line never carries one. `git quilt status` lists each branch's open patches, where each now is, and who it is for (`--json` has the same under `patches`). `--log FILE` writes each step as a line of JSON. `--keep` leaves the plan's branch unmerged.

## Assign a function, or lock a file

```bash
git quilt assign --for search-index src/search.py::build_index   # only that branch may change it
```

`git quilt assign` gives a function, a file or a directory to one branch, as an issue is assigned to a person. Another branch that changes it will not merge. `git quilt lock` is the command's other name, and without `--for` it keeps every branch from changing the path, which is how tests or a specification are kept from being edited to fit the code:

```bash
git quilt lock tests/
git quilt unlock tests
```

## Commands

| Command | |
|---|---|
| `git quilt switch BRANCH` | a shell on a branch, made if new. `--from OTHER` starts it from another branch |
| `git quilt run BRANCH -- COMMAND` | a command or an agent there. `--merge` merges when it succeeds |
| `git quilt status` | branches in flight, overlaps, patches and locks. `--json` for data |
| `git quilt merge BRANCH` | merge into the branch it started from, or the main line. The check command runs first if a signature changed. `--check COMMAND`, `--always`, `--no-check` |
| `git quilt plan FILE` | declare patches, fill them in parallel, merge |
| `git quilt assign --for BRANCH PATH…` | give files or functions to one branch |
| `git quilt lock PATH…` | keep every branch from merging a change to a file, a directory or a function |
| `git quilt locks`, `unlock` | list and release locks and assignments |
| `git quilt clean BRANCH` | delete a branch's view; the branch stays |
| `git quilt brief` | a briefing for an agent, built from what the repository already has |
| `git quilt init` | what quilt found in the repository; writes nothing |
| `git quilt mcp` | the same functions as tools over the Model Context Protocol |
| `git quilt survey` | how a repository's own history collides |

For how it works, see [design](design.md). For what is built and what is not verified, see [status](status.md).
