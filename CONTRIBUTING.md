# Contributing

quilt is written in Rust. You need a Rust toolchain (`rustup` reads `rust-toolchain.toml` and installs the pinned one), [uv](https://docs.astral.sh/uv/) for the test harness, and `git`.

```bash
cargo build
```

builds the binary at `target/debug/git-quilt`. The tests are black-box: they run that binary as a command and never import it. They are written in Python and live in `tests/conformance/`. `uv run pytest -q -n auto` runs them, and builds the binary first when it is missing. Set `QUILT_BIN` to test another binary. `cargo test` runs the few unit tests inside the Rust source.

```bash
scripts/check
```

`scripts/check` runs `cargo fmt --check`, `cargo clippy --all-targets -- -D warnings`, `cargo build`, `cargo test`, `ruff check`, `ruff format --check` and the pytest suite, in that order. Some tests need `passt` (for the private ports) or an unprivileged overlay mount, and are skipped with the reason where the machine has neither.

- Take work from the step marked **next** in [docs/status.md](docs/status.md).
- Keep changes small, each leaving the check green.
- Update the docs and status in the same change as the code they describe.
- Say plainly what is unbuilt or unverified.
- Commit subjects are `<type>: <summary>`, with type one of feat, fix, docs, test, refactor, chore.
- Add a test to `tests/conformance/` that drives the command line for every behaviour you add or change.
- No per-language code. If a language needs special handling, find the general rule or leave the coarse fallback in place.
