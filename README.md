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

`survey` reads a repository's history and treats each commit as one agent's change. Commits within a window of each other are treated as if they had been in flight together. It reports how often they collide by file, by unit, and under a rule for each kind of shared surface, and how often a commit changes a signature that already existed.

```text
500 commits, window of 8, 3472 pairs

                          by file   by unit   by kind
  pairs that collide       22.6%     20.7%      5.2%
  commits blocked          63.8%     60.4%     29.0%

  file collisions removed by unit claims     8.0%
  file collisions removed by kind rules     77.0%
  commits that change an existing edge      20.2%
  changed files split into units            49.5%

  kind of surface   files changed   pairs sharing one   still colliding
  code                        819                  70                70
  list                        609                 659               125
  derived                     214                  67                 0
  opaque                       13                   0                 0

  among the 281 pairs that share a file split into units
    removed by unit claims                  31.7%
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
| File collisions removed by unit claims | 8.0% | 7.8% |
| File collisions removed by kind rules | 77.0% | 90.2% |
| Commits blocked, by file | 63.8% | 57.2% |
| Commits blocked, under kind rules | 29.0% | 10.2% |
| Commits that change an existing edge | 20.2% | 14.0% |
| Changed files split into units | 49.5% | 44.3% |

Unit claims on their own remove about 8% of file collisions. Most contention is on list surfaces: the changelog accounts for 373 colliding pairs in flask and 233 in ripgrep, and manifests, workflow files and import blocks follow. `Cargo.lock` alone accounts for 196 pairs in ripgrep. Treating lists as sets of lines and derived files as regenerated removes most of what unit claims leave.

Among only the pairs that share a file that splits into units, unit claims remove 32% (flask) and 44% (ripgrep) of collisions, and kind rules 69% and 72%.

These figures are upper bounds on what the rules would deliver, for three reasons.

- The list rule compares sets of lines and ignores position. Two entries added at the same place commute here, and a real merge has to choose an order for them.
- A derived file is assumed to regenerate cleanly. The survey does not run any generator.
- History overstates contention in the first place, since neighbouring commits are often one maintainer building on their own last change.

## How it stays small

Nothing in quilt is written per language. A unit is any syntax node with a name and a body, a rule read off the tree-sitter grammars. A file with no grammar is one unit, which is always correct and only less parallel. Finer analysis is added where a measurement shows it is needed.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Run `scripts/check` before pushing.

## Licence

MIT. See [LICENSE](LICENSE).
