# quilt

Several coding agents on one repository, without a worktree each. `git quilt switch BRANCH` is `git switch` that disturbs nobody: each branch gets the whole repository to itself, at the repository's own path, with the installed dependencies already there. Inside, an agent works exactly as it always does. Its work is saved to the branch, and `git quilt merge` puts it on the main line.

Pre-alpha. The loop below runs as a prototype on Linux and is tested; the macOS path is written and has never run. [docs/status.md](docs/status.md) says what is built, what is unverified, and holds the measurements. [docs/design.md](docs/design.md) explains the model.

## Why

Parallel agents are usually given a worktree each. That buys isolation at a price: every worktree needs its own dependencies and build cache, the checkouts drift apart, work left in a forgotten worktree is lost, and the collisions arrive together at merge time.

quilt treats the repository like a database under snapshot isolation.

- **A task is an ordinary branch.** `git log`, `git push` and `gh pr create` work on it as on any branch. Unfinished work is always a commit on it, so there is nothing to lose.
- **Each branch has a private view of the repository.** On Linux it is an overlay mount over the main checkout, made in about 20 ms, at the repository's own path, sharing the dependencies. On macOS it is meant to be a copy-on-write clone. Anywhere else it is a plain checkout.
- **Work is holes and plugs, not test-first.** A function's signature is a contract and its body is a hole. A hole can be held open with a stand-in body, like a polyfill, so everything written against it already runs, and reserved for the branch that will fill it. A branch that only fills bodies cannot break anyone else, so it merges at once. The repository's check runs only when a signature changes, which is about one commit in five in the histories measured.
- **Nothing is refused.** Agents do not wait for each other. The first branch to merge wins, and a later one that truly conflicts settles it with a plain `git merge` inside its own view.
- **Most collisions are not real.** Changelogs, manifests and lockfiles are where branches overlap, and they get rules of their own.
- **It leaves no trace.** No file, hook or setting is added to the repository or to a harness. quilt's state is ordinary branches, a few refs under `refs/quilt/` and a cache under `.git/quilt/`.

## Try it

It needs Git, [uv](https://docs.astral.sh/uv/) and, for the fast path, Linux 5.11 or later.

```bash
uv tool install git+https://github.com/drksci/quilt
```

Start an agent, or any command, on a branch. The branch is made if it is new.

```bash
git quilt run fix-login -- claude
```

Or open a shell there.

```bash
git quilt switch fix-login
```

Inside, the agent edits files, runs the tests and commits as usual. Start as many as wanted, each on its own branch, at the same time. Then see what is in flight:

```bash
git quilt status
```

```text
main  49943b5a
├─ json-import  1 edit, 2 files, idle 0 s, overlay view
│    ~ list    CHANGES.rst::<top>
│      list    src/flask/app.py::<top>
└─ rename-index  1 edit, 2 files, idle 0 s, overlay view
     ~ list    CHANGES.rst::<top>
       code    examples/tutorial/flaskr/blog.py::index
       code    examples/tutorial/flaskr/blog.py::index_page

overlaps
  ~ CHANGES.rst::<top>  json-import, rename-index  entries commute
```

`~` marks a surface two branches both change where both changes can stand. `!` marks one where they collide. Merge a finished branch:

```bash
git quilt merge fix-login
```

That merges onto the current main line without touching a checkout and moves the branch pointer atomically. If the branch changes a signature, the repository's check is first run on the result in a fresh view. A refusal says what to do next. `git quilt run BRANCH --merge -- COMMAND` does the work and the merge in one step.

To split a change between agents, declare the functions with stand-in bodies, merge that, and reserve each one for the branch that will fill it. `status` then lists each hole as open or being filled.

```bash
git quilt lock --task login-form src/forms.py::LoginForm
```

To keep agents from changing something, such as the tests or a specification, lock it. A branch that changes it will not merge.

```bash
git quilt lock tests/
```

## Hand it to an agent

Nothing has to be configured. Tell the agent:

> Use quilt for parallel development: https://github.com/drksci/quilt/blob/main/docs/agents.md

`git quilt brief` prints a briefing fitted to the repository: it lists the rule files, tools, pipelines and check commands already there and tells the agent to keep following them. For an agent with no shell, `git quilt mcp` serves the same functions as tools over the Model Context Protocol.

## What the history says

```bash
git quilt survey
```

`survey` reads a repository's history and treats each commit as one agent's change. Commits within a window of each other are treated as if they had been in flight together. It reports how often they collide by file, by unit, and under a rule for each kind of shared surface, and how often a commit changes a signature that already existed.

```text
500 commits, window of 8, 3472 pairs

                          by file   by unit   by kind
  pairs that collide       22.6%     20.7%      5.2%
  commits blocked          63.8%     60.4%     29.0%

  file collisions removed by unit locks     8.0%
  file collisions removed by kind rules     77.0%
  commits that change an existing edge      20.2%
  changed files split into units            49.5%

  kind of surface   files changed   pairs sharing one   still colliding
  code                        819                  70                70
  list                        609                 659               125
  derived                     214                  67                 0
  opaque                       13                   0                 0

  among the 281 pairs that share a file split into units
    removed by unit locks                  31.7%
    removed by kind rules                   69.0%
```

Grammars are fetched the first time a language is seen, so the first run needs a network connection.

## Kinds of shared surface

| Kind | What it is | Rule the survey applies |
|---|---|---|
| code | a named unit: function, method, class | two changes collide |
| list | text in no named unit: the loose top level of a code file (imports, constants), or the whole of a text file with no units (changelog, manifest, workflow) | two changes commute unless one removes a line the other added or removed |
| derived | a generated file: marked `linguist-generated` in `.gitattributes`, carrying a generator's notice in its first five lines, or named as a lockfile | never collides; it would be regenerated |
| opaque | a file that cannot be read as lines (binary, or over 1 MB) | two changes collide |

## First results

Two public repositories, the last 500 non-merge commits of each, window of 8.

| | flask at `49943b5a` | ripgrep at `3e85c6c` |
|---|---|---|
| Pairs that collide by file | 22.6% | 21.4% |
| Pairs that collide by unit | 20.7% | 19.8% |
| Pairs that collide under kind rules | 5.2% | 2.1% |
| File collisions removed by unit locks | 8.0% | 7.8% |
| File collisions removed by kind rules | 77.0% | 90.2% |
| Commits blocked, by file | 63.8% | 57.2% |
| Commits blocked, under kind rules | 29.0% | 10.2% |
| Commits that change an existing edge | 20.2% | 14.0% |
| Changed files split into units | 49.5% | 44.3% |

Unit locks on their own remove about 8% of file collisions. Most contention is on list surfaces: the changelog accounts for 373 colliding pairs in flask and 233 in ripgrep, and manifests, workflow files and import blocks follow. `Cargo.lock` alone accounts for 196 pairs in ripgrep. Treating lists as sets of lines and derived files as regenerated removes most of what unit locks leave.

Among only the pairs that share a file that splits into units, unit locks remove 32% (flask) and 44% (ripgrep) of collisions, and kind rules 69% and 72%.

About three commits in four change no signature: 52% (flask) and 56% (ripgrep) touch no code unit at all, and a further 24% and 22% change bodies only. A later commit used a unit that an earlier one in its window had just added in 4 and 2 pairs out of 3,472.

These figures are upper bounds on what the rules would deliver, for three reasons.

- The list rule compares sets of lines and ignores position. Two entries added at the same place commute here, and a real merge has to choose an order for them.
- A derived file is assumed to regenerate cleanly. The survey does not run any generator.
- History overstates contention in the first place, since neighbouring commits are often one maintainer building on their own last change.

## How it stays small

Nothing in quilt is written per language. A unit is any syntax node with a name and a body, a rule read off the tree-sitter grammars. A file with no grammar is one surface, which is always correct and only less parallel. Merging starts from Git's own merge. Anything finer is added where a measurement shows it is needed.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Run `scripts/check` before pushing.

## Licence

MIT. See [LICENSE](LICENSE).
