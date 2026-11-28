# Changelog

## Unreleased

- Added `git quilt survey`, which measures collisions in a repository's history by file, by unit and under a rule per kind of shared surface (code, list, derived, opaque), the shape of each commit, and how often a later commit uses a unit an earlier one added.
- Fixed the coverage figure in `survey`: a file with a grammar but no named unit (Markdown, TOML) no longer counts as split into units. On flask the figure moves from 93.6% to 49.5%.
- `survey` finds units with a tree-sitter query, not a walk from Python.
- Added `git quilt switch BRANCH` and `git quilt run BRANCH -- COMMAND`: a shell or a command on an ordinary branch, in a private view of the repository made as an overlay mount, a copy-on-write clone or a plain checkout. What the command writes is committed to the branch when it ends. `git quilt clean` deletes a view.
- Added `git quilt merge`, and `run --merge`. A branch that changes no signature merges without a check; one that does has the repository's check run on the result first. A conflicting list file is merged as the union of both sides.
- Added `git quilt status`, which draws the branches in flight, marks where two overlap and whether they collide, and lists holes and what a person has locked.
- Added locks as refs with `git quilt lock`, `locks` and `unlock`: a person's lock stops a branch that changes it from merging, and `--task` reserves units for the branch that will fill them.
- Added `git quilt init`, a first look at a repository that writes nothing, and `git quilt brief`, a briefing for an agent built from what the repository already has.
- Added `git quilt mcp`, which serves quilt as tools for an agent over the Model Context Protocol.
- Added `docs/agents.md`, a page an agent can be pointed at to start using quilt.
- Added `scripts/measure-view`, which times views on a repository.
- Rewrote the design around snapshot isolation, holes and plugs, with the platform facts and related work checked against their sources.
