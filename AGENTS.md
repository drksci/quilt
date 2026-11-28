# quilt

Git subcommands that let several agents work on one repository at once, each on its own branch in a private view. Rust, `src/`; the tests are black-box, run from Python (`tests/conformance/`), and so are the benchmark and chart scripts in `scripts/`. Alpha: the loop (work on a branch in a view, save, merge, plan) runs and is tested on Linux.

- Read [docs/design.md](docs/design.md) for the model and [docs/status.md](docs/status.md) for what exists and the step marked **next**.
- Run `scripts/check` before every commit. It runs `cargo fmt --check`, `cargo clippy`, `cargo build`, `cargo test`, `ruff check`, `ruff format --check` and the pytest suite, in that order.
- Enforced behaviour is the code and its passing tests. The design page describes intent.
- No per-language code. Units come from one rule over tree-sitter grammars.
- Every capability keeps a coarse fallback that is correct. Build the finer tier only after a measurement shows the need, and record the measurement in status.
- The aim is the outcome with less overhead than a worktree per agent, not determinism for its own sake. Use the agent's own judgement, or a hook, where a task is one of judgement: what a request splits into, what a patch's stand-in should return, how to settle a conflict, how to regenerate a file. Keep plain code for what must never be wrong: what merges, what the main line holds, and what is reported as done.
- Errors say what to do next.
- Every claim on a page is backed where it is made: a compact table or chart of the figures, or a link straight to the evidence (a test, a recorded run, a section of status or scenarios). A claim with no evidence is cut or marked as not verified.
- Update docs, status and the changelog in the same change as the code.
- Commit subjects are `<type>: <summary>` (feat, fix, docs, test, refactor, chore).
- Prose is third person, Australian English, with no hype.
- Before writing docs or drawing anything, read [.claude/skills/explain/SKILL.md](.claude/skills/explain/SKILL.md): plain words, real things in pictures, one palette in `scripts/tokens.py`.
