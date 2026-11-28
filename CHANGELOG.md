# Changelog

## Unreleased

- Added `git quilt survey`, which measures file-level against unit-level collisions in a repository's history.
- `survey` now sorts every touched surface into a kind (code, list, derived, opaque) and reports the collisions that remain under a rule per kind.
- Fixed the coverage figure in `survey`: a file with a grammar but no named unit (Markdown, TOML) no longer counts as split into units. On flask the figure moves from 93.6% to 49.5%.
- `survey` finds units with a tree-sitter query, not a walk from Python. 500 flask commits take 7.6 s, down from 9.0 s.
- Added a prototype of task refs: `git quilt write` and `git quilt read` keep a task's edits as commits under `refs/quilt/tasks/` without touching the checkout.
- Added a prototype of views: `git quilt run` runs a command in an overlay mount, a copy-on-write clone or a plain checkout of a task, and `git quilt drop-view` deletes it.
- Added `scripts/measure-view`, which times task writes and each kind of view on a repository.
- `git quilt run` with no command opens a shell in the task's view.
- Rewrote the design around Git's object store as the layered filesystem, with the platform facts and related work checked against their sources.
- Added `git quilt status`, which draws the tasks in flight and marks where two tasks overlap and whether they collide.
- Added `git quilt init`, a first look at a repository that writes nothing.
- Added `git quilt mcp`, which serves quilt as tools for an agent over the Model Context Protocol.
- Added `docs/agents.md`, a page an agent can be pointed at to start using quilt.
