# Benchmarks

Four agents work on one repository at the same time, once with a worktree each and once with quilt. The figures and replays are on the [benchmarks page](https://drksci.github.io/quilt/pages/), which draws them from the result files beside it.

## Results

<picture><source media="(prefers-color-scheme: dark)" srcset="img/wpdisk-dark.svg"><img alt="Disk added by four agents on seven WordPress changes. A worktree each adds 341 to 583 MB. quilt adds 1 MB." src="img/wpdisk-light.svg" width="100%"></picture>

Seven changes from WordPress's history, four scripted agents each, one run per change. No model runs: each agent applies its share of the change's own diff, so the figures are the tools' own cost.

| Change | Withheld tests passing, both tools | Disk, worktrees | Disk, quilt | Time, worktrees | Time, quilt |
|---|---|---|---|---|---|
| one careful helper for stripping script tags | 207 of 207 | 414 MB | 1 MB | 4.0 s | 2.8 s |
| three gaps in the Secrets API | 63 of 63 | 583 MB | 1 MB | 5.4 s | 5.4 s |
| bcrypt for passwords, BLAKE2b for keys | 195 of 195 | 490 MB | 1 MB | 5.9 s | 2.7 s |
| one public answer to 'does this theme have a theme.json' | 20 of 20 | 341 MB | 1 MB | 6.6 s | 2.2 s |
| abilities declare the capabilities they need | 180 of 180 | 543 MB | 1 MB | 6.3 s | 3.0 s |
| unicode email addresses | 300 of 300 | 524 MB | 1 MB | 5.5 s | 3.1 s |
| revisions and autosaves for templates in the REST API | 22 of 22 | 414 MB | 1 MB | 5.2 s | 2.6 s |

- Each change was run once, which is too few to put an interval on any figure.
- Both tools accepted every merge. Time with scripted agents is mostly each tool's fixed cost: worktrees set up four copies, and quilt runs the repository's tests before a merge that changes a signature.
- No run with real agents on WordPress has been counted. Nothing here compares agent cost or time ([status](status.md#wordpress-seven-real-changes-both-ways)).

Result files:

| File | Holds |
|---|---|
| [pages/results-wordpress.json](pages/results-wordpress.json) | The seven WordPress changes, scripted agents |
| [pages/results.json](pages/results.json), [pages/results-live.json](pages/results-live.json) | Earlier runs on a small Python project: four scenarios, scripted and with real agents. Kept as history; being replaced by WordPress scenarios |
| [pages/results-real.json](pages/results-real.json) | Earlier real-agent runs on a Python library. Kept as history |

To see the page from a clone, serve `docs/pages/` with any static server, for example `python3 -m http.server -d docs/pages`.

## Method

### What is compared

Four agents work on one repository, [WordPress](https://github.com/WordPress/wordpress-develop) (6,989 tracked files), at the same time, in two ways.

| Arm | How |
|---|---|
| A worktree per agent | `git worktree add`, set the test tools up there, work, commit, then `git merge` each branch into the main checkout |
| quilt | One `git quilt plan` file: each agent works on its own branch in a view of the repository, and the branches are merged by `git quilt merge` |

For each arm the log holds every step: when it started, how long it took, whether it succeeded, what it said, and where every branch stood afterwards. With real agents it also holds every turn: when it began and ended, its tokens, and each tool call. The results are stamped with the versions of quilt, Git, the agent and the model. The page replays those logs.

### Two kinds of agent

| Kind | What it is | Use it for |
|---|---|---|
| Real agents | Claude Code, headless, one process per agent. Each is given its instruction in plain words and told nothing about how the repository is shared | The whole workflow, turns and cost included |
| Scripted agents | Each makes a fixed edit and runs the test suite | The cost of the mechanics alone: making a workspace, keeping agents apart, merging |

Where a merge conflicts or is refused, a real agent is asked to settle it: in the main checkout for the worktree arm, and in its own branch for quilt, handed quilt's own message. Those runs count towards the turns and the cost.

A script settles a conflict in a fraction of a second. Count those steps and do not read their time.

### What is measured

| Measure | Meaning |
|---|---|
| Resolved | 1 if the tests pass on the main line at the end and every part merged, otherwise 0. Parts that never merged are counted separately (`parts_unmerged`) |
| Interference | How often agents got in each other's way: merges that conflicted or were refused, plus pieces of work an agent had to redo, per agent |
| Slowdown | Wall-clock time over the ideal. The ideal is the time the slowest agent took for its own task, which is what the run would take if working side by side cost nothing |
| Disk | What the agents' workspaces add on disk. A worktree is a full copy of the files with its own install of the dependencies. A quilt view is a copy-on-write layer that shares every file with the main checkout until the agent changes one |
| Cost | What the agents cost in US dollars |

Disk is the most the tool added while the agents worked, read with `du`.

- For the worktrees it is read when all four exist.
- For quilt it is read five times a second while the plan runs, because a merge removes the branch's view.
- The published runs with real agents read quilt's figure once at the end. Run again with the peak reading and scripted agents, the figure is the same 1 MB: a view in which a Python project's 494 tests have run holds 76 KB.

### How the score is computed

The score is success weighted by time, modelled on "success weighted by path length" (SPL; Anderson et al., 2018, *On Evaluation of Embodied Navigation Agents*).

- For each task it is resolved × ideal time ÷ actual time.
- The score is the mean over the tasks, out of 100.
- A tool scores 100 only if every task ends with passing tests in the time the agents' own work takes.
- A task that ends with failing tests scores nothing, however fast it was.

`scripts/bench` ends by running `scripts/bench_table.py`, which computes all of this from the logged runs and writes `docs/pages/leaderboard.json` for the replay page.

### Limits of a reading

- One run per scenario. Runs with real agents vary by several seconds, and an agent may take a different number of turns each time.
- The dependency caches were warm, which favours the worktree arm.
- The tasks are small. They show how the two ways behave when agents overlap, and say little about large changes.
- One harness and one model have been run.

## Tasks

### The four toy scenarios

These ran on a small Python project and are due to be redone on WordPress ([status](status.md#next)). There are four scenarios, of rising overlap.

1. **Disjoint work.** Each agent adds a function to a different file.
2. **Four patches in one file, and one changelog.** A plan declares four functions with stand-in bodies. Each agent fills one and adds a changelog entry at the top of the same list.
3. **Two agents change the same function.** Two rewrite `clamp` differently, and two change other functions.
4. **A signature changes under another agent's code.** One makes `clamp`'s bounds keyword-only while another adds a test that calls it the old way. The two merge without a textual conflict.

A task is one request given to four agents at once. It is described by how much the agents' work overlaps, counted over the six pairs of agents: how many pairs change the same file, how many change the same function, and in how many one agent calls a function whose signature the other changes.

| Task | Agents | Pairs sharing a file | Pairs sharing a function | Pairs that depend |
|---|---|---|---|---|
| independent | 4 | 0/6 | 0/6 | 0/6 |
| same file | 4 | 6/6 | 0/6 | 0/6 |
| same function | 4 | 6/6 | 1/6 | 0/6 |
| dependent | 4 | 3/6 | 0/6 | 1/6 |

### Tasks from other projects' history

`scripts/bench_tasks.py` holds thirteen tasks taken from commits that maintainers merged. Each starts from the commit's parent, gives the agents the request in a sentence, and is judged by the tests the commit added, which the agents never see. `verify` confirms for each that the parent fails those tests and the commit passes them.

| Task | Repository | Language | Commit | Tests withheld |
|---|---|---|---|---|
| `httpx-proxy` | encode/httpx | Python | `f8981f3d` | pytest |
| `click-deprecated` | pallets/click | Python | `5961d31f` | pytest |
| `click-flag-envvar` | pallets/click | Python | `9caedb92` | pytest |
| `attrs-converter` | python-attrs/attrs | Python | `f5683b85` | pytest |
| `commander-help-groups` | tj/commander.js | JavaScript | `c324ea3d` | jest, 92 tests |
| `cobra-completion-desc` | spf13/cobra | Go | `8cb30f9c` | `go test`, 251 tests |
| `ripgrep-max-bytes` | BurntSushi/ripgrep | Rust | `5302ffae` | `cargo test`, 4 tests |
| `bat-fallback-syntax` | sharkdp/bat | Rust | `844bfded` | `cargo test`, 222 tests, 4 fail at the parent |
| `jq-trim` | jqlang/jq | C | `be437ec0` | jq's own suite, 681 tests, 4 fail at the parent |
| `ytdlp-exec-safe` | yt-dlp/yt-dlp | Python | `5faffa99` | pytest, 57 tests, none can run at the parent |
| `black-comparison-parens` | psf/black | Python | `f33c3e3c` | pytest, 281 tests, 1 fails at the parent |
| `git-branch-forked` | git/git | C | `876029be` | Git's own test script, 183 tests, 11 fail at the parent |
| `git-add-resolved` | git/git | C | `94cf6217` | Git's own test script, 7 tests, 6 fail at the parent |

Each task carries its own install command, test command and way of counting results, so the runner, `scripts/bench_real.py`, has no step that assumes a language.

A dry run applies the maintainer's change in four parts with no agent, which checks the runner and measures set-up alone. Measured once on the machine described below:

| Task | A worktree per agent | quilt views |
|---|---|---|
| `commander-help-groups` | 4.9 s, 571 MB | 2.5 s, 1 MB |
| `cobra-completion-desc` | 1.4 s, 4 MB | 3.1 s, 1 MB |
| `ripgrep-max-bytes` | 50.9 s, 1,965 MB | 3.8 s, 1 MB |

- The quilt figure is small because a dry run only applies changes. A build inside a view writes to that view's layer: one `cargo test --no-run` rebuild added 258 MB.
- On cobra, where there is little to install, the worktrees were faster.
- No agent has run the three new tasks yet.

## Hardware and runs

Set-up cost was measured once with `scripts/bench-setup` on a 4-core 2.1 GHz Xeon, Linux 6.18, ext4, with warm dependency caches. Four agents, each given a workspace and running one command, started together.

| Repository | Command | A worktree per agent | quilt views |
|---|---|---|---|
| a Python project (`.venv`, 214 MB) | `uv sync`, then 494 tests | 4.2 s, 268 MB | 2.2 s, 1 MB |
| ripgrep `3e85c6c` (`target`, 400 MB) | `cargo build` | 33.2 s, 1,616 MB | 0.3 s, 1 MB |
| vite `7d0c054` (`node_modules`, 797 MB) | `pnpm install`, then `eslint --version` | 4.5 s, 1,072 MB | 0.9 s, 1 MB |

These are overlay views. Other kinds of view:

- A copied view, which a filesystem without copy-on-write gets, took 3.0 s and 223 MB to make for a Python project, and its commands then ran as fast as in the main checkout.
- A cloned view, on APFS, Btrfs or XFS, has not been measured here. [Status](status.md) has the Linux measurements on XFS and Btrfs.

## Reproduce

```bash
scripts/bench
```

That runs the toy scenarios on a small Python project. The WordPress changes are run by `scripts/bench_real.py`, with no model by default (it needs `php`, `curl` and MariaDB, as `scripts/bench_tasks.py` explains):

```bash
scripts/bench_real.py wp-script-tag-helper docs/pages/results-wordpress.json --work /tmp/wp --dry-run
```

With real agents, which spends tokens, replace `--dry-run` with `--agent claude`.

Both write JSON to `docs/pages/`. The page needs nothing regenerated. The README's summary picture is redrawn from the same JSON by the same command.

## Add a result

A run is one combination of three things. Each is a table of adapters in `scripts/bench_scenarios.py`, with one entry each so far for the agent and the method.

| Variable | Flag | What it is | Covered so far |
|---|---|---|---|
| Tool | `--tool` | What keeps the agents apart and brings their work together | quilt, git worktree |
| Agent | `--agent` | The command-line agent that does the work | Claude Code |
| Method | `--method` | A workflow layered on the agent, such as Spec Kit. "default" is the agent on its own | default |

Add the adapter, then run `scripts/bench` with the flag. It writes the JSON to `docs/pages/`, and `scripts/bench_table.py` computes the scores into `docs/pages/leaderboard.json`. Then add the row to the results table above.
