# quilt

Several coding agents, one working tree, one branch. quilt is a set of Git subcommands that lets agents edit the same checkout at once by claiming functions instead of files, and lands each change only after it passes the repository's own checks against the current head.

Only the first command, `git quilt survey`, is built. `claim` and `land` are designed in [docs/design.md](docs/design.md) and not written yet. [docs/status.md](docs/status.md) keeps the line between the two.

## Why

Parallel agents are usually given a worktree each. That buys isolation at a price: every worktree needs its own dependencies and build cache, the checkouts drift apart, work left in a forgotten worktree is lost, and the collisions arrive together at merge time.

quilt keeps one checkout and moves the isolation to two smaller places.

- A claim is a Git ref on one unit (a function, method or class), so two agents can work in the same file.
- Each task has a branch from its first edit, written with Git plumbing and never checked out. Unlanded work is always a commit on a ref, so there is nothing to switch and nothing to lose.
- A land splices the claimed units onto the current head, runs the checks in a throwaway copy-on-write snapshot, and moves the branch with a compare-and-swap.

## Try it

```bash
uv tool install git+https://github.com/drksci/quilt
```

```bash
git quilt survey
```

`survey` reads a repository's history and treats each commit as one agent's change. Commits within a window of each other are treated as if they had been in flight together. It reports how often they collide by file and how often by unit, and how often a commit changes a signature that already existed.

```text
500 commits, window of 8, 3472 pairs

                          by file   by unit
  pairs that collide       22.6%     20.7%
  commits blocked          63.8%     60.4%

  file collisions removed by unit claims     8.0%
  commits that change an existing edge      20.2%
  changed files split into units            93.6%
```

Grammars are fetched the first time a language is seen, so the first run needs a network connection.

## First results

Two public repositories, the last 500 non-merge commits of each, window of 8.

| | flask at `49943b5a` | ripgrep at `3e85c6c` |
|---|---|---|
| Pairs that collide by file | 22.6% | 21.4% |
| Pairs that collide by unit | 20.7% | 19.8% |
| File collisions removed by unit claims | 8.0% | 7.8% |
| Commits that change an existing edge | 20.2% | 14.0% |

Unit claims on their own remove about 8% of file collisions in these two histories, which is far less than the design assumed. The contested surfaces are mostly not functions: the changelog accounts for 373 colliding pairs in flask and 233 in ripgrep, followed by lockfiles and manifests. History also overstates contention, since neighbouring commits are often one maintainer building on their own last change.

The roadmap changed as a result. Shared surfaces come in at least three kinds (code units, append-only lists, derived files) and each needs its own rule. That work now comes before `claim` and `land`.

## How it stays small

Nothing in quilt is written per language. A unit is any syntax node with a name and a body, a rule read off the tree-sitter grammars. A file with no grammar is one unit, which is always correct and only less parallel. Finer analysis is added where a measurement shows it is needed.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Run `scripts/check` before pushing.

## Licence

MIT. See [LICENSE](LICENSE).
