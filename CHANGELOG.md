# Changelog

## Unreleased

- Added `git quilt survey`, which measures file-level against unit-level collisions in a repository's history.
- `survey` now sorts every touched surface into a kind (code, list, derived, opaque) and reports the collisions that remain under a rule per kind.
- Fixed the coverage figure in `survey`: a file with a grammar but no named unit (Markdown, TOML) no longer counts as split into units. On flask the figure moves from 93.6% to 49.5%.
- `survey` finds units with a tree-sitter query, not a walk from Python. 500 flask commits take 7.6 s, down from 9.0 s.
