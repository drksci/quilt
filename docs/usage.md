# Usage

For a person. An agent should be given [llms.txt](llms.txt).

## Install

quilt needs Git and [uv](https://docs.astral.sh/uv/).

```bash
uv tool install git+https://github.com/drksci/quilt
```

Or run it without installing, with `uvx --from git+https://github.com/drksci/quilt git-quilt` in place of `git quilt`.

## Work on a branch

```bash
git quilt run fix-login -- claude        # an agent on its own branch
git quilt run add-search -- codex        # another, at the same time, at the same path
git quilt switch fix-login               # or a shell there
```

The branch is made if it is new. The agent edits files and uses `git` the way it normally would. When it stops, quilt commits whatever it left uncommitted to its branch.

```bash
git quilt status                         # who is touching what
git quilt merge fix-login                # onto the main line
```

## Plan a change

```toml
name = "search"                          # the plan's branch
declare = "sh plans/declare-search.sh"   # adds the functions as stubs: a signature, no body yet
check = "pytest -q"                      # the check command, run where a signature changed

[[fill]]
branch = "search-index"
holes = ["src/search.py::build_index"]   # the stubs this branch fills
run = "claude -p 'Fill in build_index in src/search.py. {note}'"

[[fill]]
branch = "search-query"
holes = ["src/search.py::query"]
run = "claude -p 'Fill in query in src/search.py. {note}'"
```

```bash
git quilt plan search.toml
```

Each fill is assigned its stubs, runs on its own branch at the same time as the others, and merges into the plan's branch. The plan's branch merges into the main line once no stub is left. `--log FILE` writes each step as a line of JSON. `--keep` leaves the plan's branch unmerged.

## Commands

| Command | |
|---|---|
| `git quilt switch BRANCH` | a shell on a branch, made if new. `--from OTHER` starts it from another branch |
| `git quilt run BRANCH -- COMMAND` | a command or an agent there. `--merge` merges when it succeeds |
| `git quilt status` | branches in flight, overlaps, stubs and locks. `--json` for data |
| `git quilt merge BRANCH` | merge into the branch it started from, or the main line. The check command runs first if a signature changed. `--check COMMAND`, `--always`, `--no-check` |
| `git quilt plan FILE` | declare stubs, fill them in parallel, merge |
| `git quilt lock PATH…` | keep every branch from merging a change to a file, a directory or a function. `--for BRANCH` assigns it to one branch (`git quilt assign` is the same command) |
| `git quilt locks`, `unlock` | list and release locks and assignments |
| `git quilt clean BRANCH` | delete a branch's view; the branch stays |
| `git quilt brief` | a briefing for an agent, built from what the repository already has |
| `git quilt init` | what quilt found in the repository; writes nothing |
| `git quilt mcp` | the same functions as tools over the Model Context Protocol |
| `git quilt survey` | how a repository's own history collides |

## Lock a file, or assign a function to a branch

```bash
git quilt lock tests/                                            # no branch may change it
git quilt assign --for search-index src/search.py::build_index   # one branch may
```

A branch that changes anything under a locked path will not merge, and `git quilt unlock tests` releases it. `git quilt assign` is another name for `git quilt lock`: with `--for BRANCH` it gives a function, a file or a directory to one branch, as an issue is assigned to a person. Other branches that change it will not merge.
