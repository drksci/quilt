# Status

Pre-alpha. Nothing here is released.

## Built

- `git quilt survey`: reads history and reports file-level against unit-level collisions, the edge-change rate, and the most contested units. Tested on Python and Rust sources.
- Unit extraction from any language with a tree-sitter grammar, using one rule.

## Not built

- `claim`, task branches, `land`, snapshots.
- Agent harness hooks.
- Replay and live-run benchmarks.

## Measured so far

On flask and ripgrep (500 non-merge commits each, window of 8), unit claims remove about 8% of file collisions. Changelogs, lockfiles and manifests dominate the contested list. Figures and commit ids are in the README.

Survey speed: 74 s for 500 flask commits on an Intel Mac, including the first fetch of grammars. Not optimised.

## Known gaps in survey

- Markdown, TOML and similar files parse but yield no units, so they count as "split into units" while behaving as one. The coverage figure overstates.
- Neighbouring commits by one author count as collisions.
- Renames are read as a removal and an addition.

## Roadmap

1. **next** Teach survey the three kinds of shared surface (code unit, append-only list, derived file) and report collisions per kind, so the 8% can be re-read with changelogs and lockfiles set aside.
2. Splice: lift a unit from a dirty file onto another head. Property-tested against real history.
3. `claim` and task branches.
4. `land` with a snapshot check.
5. Replay harness.
6. Live-run harness and the first scenario.
