# quilt

Git subcommands that let several agents share one working tree. Python, `src/quilt/`. Pre-alpha: `survey` is built, and task refs, views, status and the tool server exist as a prototype.

- Read [docs/design.md](docs/design.md) for the model and [docs/status.md](docs/status.md) for what exists and the step marked **next**.
- Run `scripts/check` before every commit.
- Enforced behaviour is the code and its passing tests. The design page describes intent.
- No per-language code. Units come from one rule over tree-sitter grammars.
- Every capability keeps a coarse fallback that is correct. Build the finer tier only after a measurement shows the need, and record the measurement in status.
- Errors say what to do next.
- Update docs, status and the changelog in the same change as the code.
- Commit subjects are `<type>: <summary>` (feat, fix, docs, test, refactor, chore).
- Prose is third person, Australian English, with no hype.
