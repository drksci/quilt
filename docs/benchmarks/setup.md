## Set-up cost with heavier dependencies

Four agents, each given a workspace and running one command, started together. Measured with `scripts/bench-setup` on the same system, one run each. The dependency caches were warm.

| Repository | Command | A worktree per agent | quilt views |
|---|---|---|---|
| flask `49943b5a` (`.venv`, 214 MB) | `uv sync`, then 494 tests | 4.2 s, 268 MB | 2.2 s, 1 MB |
| ripgrep `3e85c6c` (`target`, 400 MB) | `cargo build` | 33.2 s, 1,616 MB | 0.3 s, 1 MB |
| vite `7d0c054` (`node_modules`, 797 MB) | `pnpm install`, then `eslint --version` | 4.5 s, 1,072 MB | 0.9 s, 1 MB |

The worktree arm rebuilds or reinstalls what the main checkout already has. A view borrows it. pnpm and uv are fast here because they link from a warm local store; a cold cache would add the download.

These are overlay views, on Linux. A copied view, which is what a filesystem without copy-on-write gets, took 3.0 s and 223 MB to make for flask, and its commands then ran as fast as in the main checkout. A cloned view, on APFS, Btrfs or XFS, has not been measured.
