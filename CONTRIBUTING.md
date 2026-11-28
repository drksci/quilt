# Contributing

```bash
uv sync
```

```bash
scripts/check
```

`scripts/check` runs the linter, the formatter check and the tests. CI runs the same command.

- Take work from the step marked **next** in [docs/status.md](docs/status.md).
- Keep changes small, each leaving the check green.
- Update the docs and status in the same change as the code they describe.
- Say plainly what is unbuilt or unverified.
- Commit subjects are `<type>: <summary>`, with type one of feat, fix, docs, test, refactor, chore.
- No per-language code. If a language needs special handling, find the general rule or leave the coarse fallback in place.
