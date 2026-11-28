# Benchmarks

The figures and the replays are on the [benchmarks page](https://drksci.github.io/quilt/pages/), which draws them from the two result files beside it:

- [pages/results-live.json](pages/results-live.json): four real agents per scenario.
- [pages/results.json](pages/results.json): four scripted agents per scenario.

To see the page from a clone, serve `docs/pages/` with any static server, for example `python3 -m http.server -d docs/pages`.

## What is compared

Four agents work on one repository, [flask](https://github.com/pallets/flask) at `49943b5a`, at the same time, in two ways.

- **A worktree per agent.** `git worktree add`, install the dependencies there (`uv sync`, from a warm cache), work, commit, then `git merge` each branch into the main checkout.
- **quilt.** One `git quilt plan` file: each agent works on its own branch in a view of the repository, and the branches are merged by `git quilt merge`.

There are four scenarios, of rising overlap.

1. **Disjoint work.** Each agent adds a function to a different file.
2. **Four holes in one file, and one changelog.** A plan declares four functions with stand-in bodies. Each agent fills one and adds a changelog entry at the top of the same list.
3. **Two agents change the same function.** Two rewrite `clamp` differently, and two change other functions.
4. **A signature changes under another agent's code.** One makes `clamp`'s bounds keyword-only while another adds a test that calls it the old way. The two merge without a textual conflict.

For each arm the log holds every step: when it started, how long it took, whether it succeeded, what it said, and where every branch stood afterwards. With real agents it also holds every turn: when it began and ended, its tokens, and each tool call. The results are stamped with the versions of quilt, Git, the agent and the model. The page replays those logs.

## Two kinds of agent

- **Real agents.** Claude Code, headless, one process per agent. Each is given its instruction in plain words and told nothing about how the repository is shared. Where a merge conflicts or is refused, an agent is asked to settle it: in the main checkout for the worktree arm, and in its own branch for quilt, handed quilt's own message. Those runs count towards the turns and the cost.
- **Scripted agents.** Each makes a fixed edit and runs the test suite. This isolates the cost of the mechanics: making a workspace, keeping agents apart, merging. A conflict is settled by a script in a fraction of a second, so count those steps and do not read their time.

## Reading the results

- One run per scenario. Runs with real agents vary by several seconds, and an agent may take a different number of turns each time.
- The dependency caches were warm, which favours the worktree arm.
- The tasks are small. They show how the two ways behave when agents overlap, and say little about large changes.
- One harness and one model have been run.

## Reproduce

```bash
scripts/bench
```

That clones flask at the pinned commit and runs the scripted agents. With real agents, which spends about 3 US dollars of tokens:

```bash
scripts/bench /path/to/flask --agent claude
```

Both write JSON to `docs/pages/`. The page needs nothing regenerated. The README's summary picture is redrawn from the same JSON by the same command.

## Set-up cost with heavier dependencies

Four agents, each given a workspace and running one command, started together. Measured once with `scripts/bench-setup` on a 4-core 2.1 GHz Xeon, Linux 6.18, ext4, with warm dependency caches.

| Repository | Command | A worktree per agent | quilt views |
|---|---|---|---|
| flask `49943b5a` (`.venv`, 214 MB) | `uv sync`, then 494 tests | 4.2 s, 268 MB | 2.2 s, 1 MB |
| ripgrep `3e85c6c` (`target`, 400 MB) | `cargo build` | 33.2 s, 1,616 MB | 0.3 s, 1 MB |
| vite `7d0c054` (`node_modules`, 797 MB) | `pnpm install`, then `eslint --version` | 4.5 s, 1,072 MB | 0.9 s, 1 MB |

These are overlay views. A copied view, which a filesystem without copy-on-write gets, took 3.0 s and 223 MB to make for flask, and its commands then ran as fast as in the main checkout. A cloned view, on APFS, Btrfs or XFS, has not been measured.

## Results table

`scripts/bench` ends by running `scripts/bench_table.py`, which reduces the logged runs to one row for each system and model and writes `docs/pages/leaderboard.json` for the replay page.

| System | Model | Resolved ↑ | Clean merges ↑ | Time ↓ | Cost ↓ |
|---|---|---|---|---|---|
| quilt 0.1.0 | claude-sonnet-5-5 | 4/4 | 17/18 | 26.9 s | $0.35 |
| git worktree 2.43.0 | claude-sonnet-5-5 | 3/4 | 11/17 | 37.7 s | $0.41 |
| quilt 0.1.0 | none (scripted edits) | 4/4 | 17/19 | 7.0 s | n/a |
| git worktree 2.43.0 | none (scripted edits) | 3/4 | 11/17 | 4.4 s | n/a |

Four tasks on flask, four agents working at once on each, one run per task. Resolved counts tasks whose tests pass on the main line at the end. Clean merges counts merges that went in without a conflict or a refusal, of all attempted. Time is from the request to the last merge and cost is what the agents cost, each as a mean per task. One run per task is too few to put an interval on any figure.
