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
declare = "sh plans/declare-search.sh"   # adds the functions, with placeholder bodies
check = "pytest -q"

[[fill]]
branch = "search-index"
holes = ["src/search.py::build_index"]
run = "claude -p 'Fill in build_index in src/search.py. {note}'"

[[fill]]
branch = "search-query"
holes = ["src/search.py::query"]
run = "claude -p 'Fill in query in src/search.py. {note}'"
```

```bash
git quilt plan search.toml
```

`--log FILE` writes each step as a line of JSON. `--keep` leaves the plan's branch unmerged.

## Commands

| Command | |
|---|---|
| `git quilt switch BRANCH` | a shell on a branch, made if new. `--from OTHER` starts it from another branch |
| `git quilt run BRANCH -- COMMAND` | a command or an agent there. `--merge` merges when it succeeds |
| `git quilt status` | branches in flight, overlaps, holes and locks. `--json` for data |
| `git quilt merge BRANCH` | merge into the branch it started from, or the main line. `--check COMMAND`, `--always`, `--no-check` |
| `git quilt plan FILE` | declare holes, fill them in parallel, merge |
| `git quilt lock PATH…` | keep every branch from merging a change to a file, a directory or a unit. `--for BRANCH` reserves it for a branch |
| `git quilt locks`, `unlock` | list and release locks |
| `git quilt clean BRANCH` | delete a branch's view; the branch stays |
| `git quilt brief` | a briefing for an agent, built from what the repository already has |
| `git quilt init` | what quilt found in the repository; writes nothing |
| `git quilt mcp` | the same functions as tools over the Model Context Protocol |
| `git quilt survey` | how a repository's own history collides |

## Keeping agents out of something

```bash
git quilt lock tests/
```

A branch that changes anything under a locked path will not merge. `git quilt unlock tests` releases it.

## The same commands in a team's words

Three commands also answer to the words people use when they share a branch: `git quilt split` is `plan`, `git quilt claim` is `lock`, and `git quilt land` is `merge`. Either name works.
