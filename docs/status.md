# Status

Pre-alpha. Nothing here is released.

## Built

- `git quilt survey`: reads history and reports collisions by file, by unit and under a rule per kind of shared surface (code, list, derived, opaque), the edge-change rate, and the most contested surfaces. Tested on Python and Rust sources.
- Unit extraction from any language with a tree-sitter grammar, using one rule.

## Not built

- `claim`, task branches, `land`, views.
- Agent harness hooks.
- Replay and live-run benchmarks.

## Measured so far

Collisions. On flask (`49943b5a`) and ripgrep (`3e85c6c`), 500 non-merge commits each, window of 8:

| | flask | ripgrep |
|---|---|---|
| File collisions removed by unit claims | 8.0% | 7.8% |
| File collisions removed by kind rules | 77.0% | 90.2% |
| Commits blocked by file | 63.8% | 57.2% |
| Commits blocked under kind rules | 29.0% | 10.2% |
| Changed files split into units | 49.5% | 44.3% |

Most contention is on list surfaces (changelog, manifests, workflow files, import blocks) and derived files (lockfiles). The kind-rule figures are upper bounds: the list rule ignores line position, and no generator is run. The README has the full table.

Survey speed. 500 flask commits on a 4-core 2.1 GHz Xeon, grammars already fetched:

| | Wall time |
|---|---|
| Walking every syntax node from Python | 9.0 s |
| Finding units with one tree-sitter query | 7.6 s |

Of the 7.6 s, 4.3 s is the tree-sitter parse of 1,612 file versions (2.7 ms each) and 1.3 s is the query, both already native code. About 1.5 s is Python. A rewrite in another language could remove that last part only. The parse could be skipped on a repeat run by a cache keyed by blob id, and spread across cores on a first run. Neither is built, because the survey is run rarely and no measurement shows a need.

Start-up. `git quilt --version` takes 65 ms, against 15 ms for an empty Python process. This will matter once a hook runs on every tool call, and has to be measured again then.

## Known gaps in survey

- The list rule compares sets of lines. Two entries added at the same position commute in the survey, and a real merge has to order them.
- Derived files are recognised by the `linguist-generated` attribute, a generator's notice in the first five lines, or a lockfile name. Others (`go.sum`, an unmarked `package.json` companion) are read as lists. A hand-written file whose opening lines say "do not edit" is read as derived.
- The one rule finds units in some markup. reStructuredText directives have a name and a body, so a changelog can count as split into units.
- Neighbouring commits by one author count as collisions.
- Renames are read as a removal and an addition.

## Roadmap

1. **next** Splice: lift a unit from a task branch onto another head. Property-tested against real history.
2. `claim` and task branches.
3. `land` with a check in a view.
4. Replay harness.
5. Live-run harness and the first scenario.
