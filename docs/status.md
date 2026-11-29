# Status

What quilt can do today, what has been measured and how, and what is not built or not verified. The step marked **next** is at the end.

Alpha. The [latest release](https://github.com/drksci/quilt/releases/latest) has ready-built binaries for Linux (x86-64 and ARM) and macOS (Apple silicon and Intel). The loop (work on a branch in a view, save, merge, plan) runs and is tested on Linux. No person has used quilt on a Mac.

quilt is one Rust program, `git-quilt`, built from `Cargo.toml` at the root of the repository. The tests are black-box and run it as a command. The earlier Python build was removed in the move to Rust; figures below that were taken with it say so.

Releases checked by hand and in CI:

- **0.1.0**, 28 November 2026: `npx -y github:drksci/quilt --version` and the install script, each on Linux x86-64, gave `git-quilt 0.1.0`. The released wheel ran with `uvx` from a local copy.
- **0.1.1**: the same two lines gave `git-quilt 0.1.1`, and work left in a view when quilt was killed was saved by the next command.
- **0.1.1 in CI**: the `smoke` workflow passed on all four kinds of machine (Linux and macOS, x86-64 and ARM): the `npx` line, the install script, and a branch worked on in a view and merged ([run](https://github.com/drksci/quilt/actions/runs/46157197596)).

| Section | Holds |
|---|---|
| [Built](#built) | What exists |
| [Measured so far](#measured-so-far) | What was measured, and how |
| [Limits](#limits) | What is not verified, what is not built, and where the survey is unreliable |
| [Open decisions for the owner](#open-decisions-for-the-owner) | Choices that are not the code's to make |
| [Next](#next) | The step marked **next**, then the order after it |

## Built

### Branches, views and saving

Everything in these tables is built and tested on Linux unless a note says otherwise.

| What | Notes |
|---|---|
| `git quilt switch BRANCH` | Opens a shell on a branch. The branch is an ordinary Git branch, made from the main line if new, and checked out only in its view. The main checkout is not switched or written to |
| `git quilt run BRANCH -- COMMAND` | Runs a command on the branch. `run --merge` merges when the command succeeds |
| `git quilt alone -- COMMAND`, `run --alone` | Runs a command in a network namespace of its own (`unshare -Urn`, then `lo` brought up with the ioctl `SIOCSIFFLAGS`, since there may be no `ip`), so `127.0.0.1` is private to the command and there is no outside network. Per command, never per view. Every check quilt runs (the merge check, the plan's check on the outline and on each merge) runs this way unless `merge --shared` or `shared = true` in the plan says otherwise. Where a namespace cannot be made, the command runs as before and quilt says once that ports are shared. Tested on Linux in both builds. Not run on macOS, where it falls back |
| Private ports in a view | Every command in a view (`run`, `switch`, a plan's fills, `quilt_run`) runs in a user, mount and network namespace of its own, in one of two orders: `pasta` outermost, run by the real user, with the view's mount namespace and overlay made inside it (`pasta ... -- unshare -m ...`), or, where that fails or the user is root (`pasta` refuses root), the view's `unshare -Urm` first with `pasta` around the command inside it. The first order whose probe is clean is used, once per process. The probe fails closed: the command must be in a network namespace other than the machine's, with `lo` up, uid 0, owning the repository and able to run `git rev-parse` on it, and `pasta` must print nothing; otherwise ports are shared and the command runs as before. Joined to the outside network by `pasta` (package `passt`), with no privilege. `127.0.0.1` is the command's own; the machine's addresses, routes and name servers are copied; the proxy host and port in `HTTPS_PROXY` and the like, when on loopback, and the ports in `QUILT_HOST_PORTS`, are forwarded to the same port inside; a loopback resolver is replaced by an address `pasta` forwards (`--dns-forward`). `--shared` (and `shared = true` in a plan) turn it off for one command or plan. Checks keep `alone`. Whether it works is probed once per process, with `pasta` run in its own process group under a 15 s limit and then killed, because a `pasta` that fails can leave a child holding the output. Where it does not, the command runs as before and quilt says why once. Inside a view the view's own setting is inherited and nothing is probed (`QUILT_PORTS` is set for the command). Rust build; tested on Linux as root (second order) and as uid 1000 (first order), not on macOS, where it falls back, and not under the AppArmor profile Ubuntu ships for `passt`, where the failure that prompted the probe (`pasta` printed `Couldn't write to /proc/self/uid_map` and went on) is now a refusal to use it |
| Views | Made on demand under `.git/quilt/views/`. quilt takes the finest kind the machine supports: `overlay` (Linux only), `clone` (APFS, Btrfs, XFS) or `copy` (any filesystem). `checkout` (no dependencies) is used only when asked for |
| Path rewriting | In a clone or a copy, the main checkout's path is rewritten to the view's wherever a copied text file records it |
| `git quilt clean BRANCH` | Deletes a view and leaves the branch |
| Saving on the way out | When a command in a view ends, what it wrote and Git does not ignore is committed to the branch. Commits it made itself are kept as they are. `git push` from inside a view works |

### Patches, merge and plan

| What | Notes |
|---|---|
| Patches | A patch is a piece of a change marked in the source with a `quilt:patch ID` comment. It is tracked by its marker, so renaming or moving its function does not lose it. A branch cannot merge with its own patch still open, a branch that removes another branch's marker is refused, and the main line never carries one. Tested in Python, in one other language and in a file with no grammar. Not tested: a formatter that breaks the marker across lines, and Git older than 2.38 |
| Pinning | `git quilt pin FILE...` in a view assigns to the branch each function its files have just changed, so a second branch changing the same one is told at its edit (exit 2, naming the holder). `git quilt hook` does it from an agent's tool hook, reading the file from the hook's JSON. Text outside any function and files with no grammar are not pinned ([tests](https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_pin.py)) |
| `git quilt merge BRANCH` | Merges a branch into the branch it was started from (`--from`), or the main line. See the list below |
| `git quilt plan FILE` | Runs a plan as a fixed procedure. See the list below |
| `git quilt status` | Draws the branches in flight, the files and functions each changes, by kind, the overlaps marked as colliding or as able to stand, the patches and their state, and what a person has locked. `--json` gives the same as data. For loose text in a code file, and for a file one branch renames while another edits it, an overlap's verdict comes from `git merge-tree` on the two branches, so it matches what the merge will do. A branch an agent makes inside its view at or behind its own branch is not counted as another agent |
| `git quilt lock`, `locks`, `unlock` | A person's lock on a function, file or directory stops any branch that changes it from merging. `--for` assigns files or functions to a branch, all or none, whether or not they exist yet. A file and a function in it cannot be held by different holders, in either order. An assignment lapses when its branch has been idle eight hours: `locks` marks it, it still stops a merge until another branch takes it over with `assign`, and the refusal says so. `git quilt assign` is the same command as `lock` |

What `merge` does, in order:

1. Uses `git merge-tree`.
2. Merges a conflicting list file as the union of both sides. A conflict in a derived file (a lockfile) is refused with the advice to regenerate it with the project's own tool and name the file.
3. When the target is the main line, refuses with nothing changed if the main checkout has local edits to a file the merge changes, or an untracked file the merge adds.
4. Runs the repository's check in a fresh view when a signature changed on either side. Filling a patch (deleting its marker line and replacing the body) is not a signature change, wherever the marker stands. The message says that a change of layout alone counts as a change only when that is all that changed. A failed check shows the last lines of its output, and says that the check command failed to run when it could not start.
5. Moves the target with a compare-and-swap.
6. Updates the main checkout's files when the target is the main line, and takes step 5 back if that fails, so the checkout and the branch never differ.
7. Moves the assignment of a function that the branch only renamed (same body) to its new name.
8. Removes the branch, its view and its locks.

A branch with patches still assigned beneath it is refused. A file or directory assigned to a branch counts as filled by a change anywhere inside it.

What `plan` does, in order:

1. Brings the plan branch up to date with the main line if it is behind, or refuses and says how to settle the conflict.
2. Reads the outline already on the plan branch, and refuses a branch with no outline, a patch no fill is for, or a marker that names no fill.
3. Runs the check on the outline, before any fill starts.
4. Assigns the patches, all or none.
5. Runs every fill at once.
6. Merges each fill into the plan branch as soon as it is done, then merges the plan branch with the plan's check.

A fill that uses a signature another fill changes is run again with a note, for up to three rounds: before it merges if it finishes after the change, and from the plan branch as it then is if it had already merged. A check that fails after a clean merge parks the fill until the other fills have merged, and only then refuses it. A fill that fails or leaves its patch unfilled stops the plan, and the table ends by naming the step and the command to resume. Every fill not merged at the end is also named (`unmerged` rows, `NOT MERGED`), and the exit status is 1. Running the plan again skips each fill already merged into the plan's branch. In the plan file the key for the patches is `patches` (IDs) or a marker that says `for BRANCH`, a prompt can come from `prompt_file`. `--log` writes each step as a line of JSON. `git quilt unlock --for BRANCH` releases patches by marker too, and marker text under `plans/` and in `*.plan.toml` files is not a patch.

### Reports, tool server and benchmarks

| What | Notes |
|---|---|
| `git quilt init` | Reports what it found in a repository and writes nothing |
| `git quilt brief` | Turns that report into a briefing for an agent, different inside a view and outside |
| `git quilt mcp` | Serves brief, status, add, show, run, lock, merge and survey as tools over the Model Context Protocol on stdio |
| `git quilt survey` | Reads history and reports collisions by file, by function and under a rule per kind of file (code, list, derived, opaque), the shape of each commit, the rate of signature changes, and the most contested files and functions. Tested on Python and Rust sources. Its output still labels commit shapes "interiors only" and "changes an edge", which mean bodies only and a changed signature |
| Function extraction | From any language with a tree-sitter grammar, using one rule |
| `git quilt units FILE` | Prints each unit of a file as quilt finds it: name, the grammar's kind, first and last line, and the line its body starts on. `--json` gives data. A file with no grammar is one unit, `<file>`; a file with a grammar and no function has none. Tested on Python, Rust and a file with no grammar |
| [llms.txt](llms.txt) and [usage.md](usage.md) | `llms.txt` is what an agent is pointed at. `usage.md` is the same for a person |
| `scripts/bench` | Runs four toy tasks on a small Python project, and the WordPress changes through `scripts/bench_real.py`, with a worktree per agent and with quilt, with scripted or real agents (`--agent`, `--model`, `--harness`, `--scenario`). It records every turn of every agent with its tokens and tool calls, stamps the results with the versions of quilt, Git, the agent and the model, and writes them as JSON to `docs/pages/`. The page there draws the summary and the replays from that JSON in the browser |
| Pictures and wording | `scripts/demo_split.py` draws the README's two-console recording from the log, and `scripts/demo_topology.py` its still diagrams. Colours come from one palette, `scripts/tokens.py`. `.claude/skills/explain/` holds the rules for pictures and wording |
| Measuring scripts | `scripts/bench-setup` compares set-up cost on any repository. `scripts/quilt-bin` prints the path of the release build, building it when it is missing, for the benchmark scripts. The script that timed each kind of view, `scripts/measure-view`, is removed; the figures it took are kept below as history |

## Measured so far

Every figure here came from one run on one machine unless it says otherwise. The WordPress rows are the current baseline. Rows on flask, httpx, ripgrep and vite are earlier runs on other repositories, kept as history.

| Measurement | Result in one line |
|---|---|
| [Collisions](#collisions-in-history) | Locks on functions remove 7.8 to 8.0% of file collisions. Kind rules remove 77.0 to 90.2% |
| [Shape of commits](#shape-of-commits) | 14.0 to 20.2% of commits change or remove a signature |
| [Survey speed](#survey-speed) | 500 flask commits take 7.6 s to 11.9 s |
| [Start-up](#start-up) | `git quilt --version` takes 65 ms |
| [Speed on a real tree](#speed-on-a-real-tree) | WordPress: `merge` of a one-line edit 0.11 to 0.15 s, `status` 0.19 s |
| [Task refs and views](#task-refs-and-views) | An overlay view is made in 0.019 to 0.024 s |
| [Real agents, both ways](#real-agents-both-ways) | All four tasks cost $1.65 with a worktree per agent and $1.39 with quilt |
| [Scripted agents, both ways](#scripted-agents-both-ways) | quilt added 1 MB, worktrees 267 to 270 MB |
| [Clone views and hard links](#clone-views-and-hard-links) | A clone view takes a quarter to a fifth of the disk of a copy |
| [Real tasks in four languages](#real-tasks-in-four-languages) | Thirteen tasks from merged commits, each verified; three dry runs |
| [A view's size](#a-views-size-two-ways-of-reading-it) | About 6.4 MB by used space, 76 KB by `du` |

### Collisions in history

On flask (`49943b5a`) and ripgrep (`3e85c6c`), 500 non-merge commits each, window of 8:

| | flask | ripgrep |
|---|---|---|
| File collisions removed by locks on functions | 8.0% | 7.8% |
| File collisions removed by kind rules | 77.0% | 90.2% |
| Commits blocked by file | 63.8% | 57.2% |
| Commits blocked under kind rules | 29.0% | 10.2% |
| Changed files in which functions were found | 49.5% | 44.3% |

Most contention is on list files (changelog, manifests, workflow files, import blocks) and derived files (lockfiles). The kind-rule figures are upper bounds: the list rule ignores line position, and no generator is run. The README has the full table.

### Shape of commits

Same histories:

| | flask | ripgrep |
|---|---|---|
| Touch no function, method or class | 52.4% | 55.8% |
| Fill bodies only | 23.8% | 21.8% |
| Add a function new to the tree | 3.6% | 8.4% |
| Change or remove a signature | 20.2% | 14.0% |
| Pairs where the later commit uses a function the earlier one added | 4 of 3,472 | 2 of 3,472 |
| of which no kind rule sees a collision | 1 | 1 |

- A function counts as new when its name appears nowhere in the tree before the commit, and as used when a later commit's added lines mention the name. Both are textual.
- Writing a signature first and its body later would have mattered in almost no pairs, so that tier is not built.
- These are maintenance histories, and new work planned as patches may differ.

### Survey speed

500 flask commits on a 4-core 2.1 GHz Xeon, grammars already fetched, with the Python build (removed; the Rust build has not been timed on this):

| | Wall time |
|---|---|
| Walking every syntax node from Python | 9.0 s |
| Finding functions with one tree-sitter query | 7.6 s |
| The same, with commit shapes and one `git grep` per added function | 11.9 s |

Of the 7.6 s, 4.3 s is the tree-sitter parse of 1,612 file versions (2.7 ms each) and 1.3 s is the query, both already native code. About 1.5 s is Python.

- A rewrite in another language could remove that last part only. The Rust build is that rewrite, and has not been timed on this.
- The parse could be skipped on a repeat run by a cache keyed by blob id, and spread across cores on a first run.
- Neither is built, because the survey is run rarely and no measurement shows a need.

### Start-up

With the Python build, `git quilt --version` took 65 ms, against 15 ms for an empty Python process. The Rust release build takes a median of 1.9 ms over 50 runs, against 1.2 ms for `true` (same container as the ports measurements below), and `status` in a repository of one commit takes a median of 18 ms. This will matter once a hook runs on every tool call, and has to be measured again then, on a larger repository.

### Private ports in a view, measured

Linux 6.18 in a container, root, `passt` 0.0~git20240220 (Ubuntu 24.04's), Rust debug build. One run each unless stated.

- **Choice of mechanism.** `pasta` and `slirp4netns` were both tried. `slirp4netns` attaches to a namespace made by another process, so it needs a second process and a ready signal, and the machine's loopback is reached only at `10.0.2.2`, never at `127.0.0.1:PORT`, so `HTTPS_PROXY=http://127.0.0.1:33439` stopped working inside. `pasta` runs the command itself and can forward chosen loopback ports to the same port inside (`-T PORT`). It was chosen.
- **What failed first.** As real root, `pasta` drops to `nobody` and then cannot write its user namespace map; the command ran with no private network, or hung with a child still holding the pipe. Run inside `unshare -Ur` (as quilt does, the view's own namespace being one already) it works as root. As a non-root user it works too, if `/dev/net/tun` is readable (mode 0666, as on desktops; here it is 0600 root, which a non-root `pasta` cannot open). `pasta` with its defaults forwards ports bound inside to the machine's loopback, which would make two views clash again, so quilt passes `-t none -u none -U none`. `pasta` exits 0 when its command is killed by a signal, so the command runs under `sh -c '"$@"; exit $?'`.
- **The proxy.** This container's `HTTPS_PROXY` is `http://127.0.0.1:33439`, on loopback. With a bare private `localhost` the agent has no network at all. With `-T 33439` a request through it returned 200 from inside, as from outside, and a direct request to `api.github.com` got the same 403 inside as outside, so direct traffic and DNS work too.
- **Loopback resolver.** Not met in this container (`/etc/resolv.conf` names 8.8.8.8). Tried with a fake resolver on 127.0.0.53 behind a bind-mounted `resolv.conf`: unreachable from inside by itself, answered through `--dns-forward 169.254.1.1` with `nameserver 169.254.1.1`. quilt does this. Not run against a real systemd-resolved.
- **Offline.** In a network namespace with no route, `pasta` exits 1 with `External interface not usable`, so views fall back to shared ports with a note. A private `localhost` with no network would be correct there, and is not built.
- **Start-up.** `git quilt run w -- true` took 63, 79, 83 ms with `--shared`, 233, 407, 186 ms by default, and 80, 79, 82 ms with `--alone`. The difference, about 0.15 s, is the probe (about 70 ms, once per process) and `pasta` itself (about 70 ms, per command). A cache of the probe between processes would take off the first; it is not built, since a stale yes can hang.
- **The httpx check, with no `alone`.** Two `git quilt run` in two views at once, each running `tests/test_main.py` and `tests/client` of httpx at its HEAD (321 tests; 28 fail on that commit in this sandbox however they are run). With `--shared`: one finished in 4.3 s with 28 failures and the other had printed one dot and was killed at 90 s. By default: 4.9 s and 5.0 s, each with the same 28 failures and 293 passes as a single run outside quilt (3.9 s). The three extra failures that `alone` gave (a proxy fetch) did not appear, since the network is kept. One pair of runs each way.

### Speed on a real tree

WordPress `174722c6` (6,989 tracked files, full history of 65,000 commits), Linux 6.18, 4 cores, release build, a fresh copy of the clone for each build, three runs each, in seconds. Three branches in flight, one edit each.

| Command | Before | After |
|---|---|---|
| `git quilt status` | 0.889, 0.985, 0.908 | 0.196, 0.187, 0.192 |
| first `run X -- true` (a new name) | 1.143, 1.198, 1.430 | 0.261, 0.347, 0.256 |
| `run X -- true` again | 1.567, 1.262, 1.306 | 0.413, 0.392, 0.366 |
| `merge` of a one-line edit (no check ran) | 1.705, 1.586, 1.728 | 0.114, 0.137, 0.152 |

Where the time went, from a trace of each Git call: `for-each-ref --no-merged HEAD` 0.36 to 0.44 s, once per `status` and twice per `merge` (with no commit graph Git reads the whole history to prove a branch is not merged; `rev-list --branches --not HEAD` takes 4 ms); `git grep` for patch markers over a whole tree 0.15 to 0.25 s, five or six times per `merge` and once per branch in `status`; about a dozen repeated calls to find the Git directory. Parsing with tree-sitter was not a cost: only changed files are parsed. The check, when it runs, is the project's own. The probe for private ports (about 0.1 s) is paid by `status` when a branch has a view, because `status` says `private ports`; it is not paid by `merge`. The first `status` after a change searches the new tree once (0.23 s), then it is kept. `git merge` of the same edit takes 0.02 to 0.2 s, so quilt is still slower, by the merge-tree, the status read and the checkout update.

### Task refs and views

Linux 6.18 on ext4, 4-core 2.1 GHz Xeon, each repository with its dependencies installed, measured by `scripts/measure-view` (removed with the Python build, and these figures are kept as history):

| | flask `49943b5a` | ripgrep `3e85c6c` | vite `7d0c054` |
|---|---|---|---|
| Tracked files | 236 | 231 | 3,023 |
| Checkout with dependencies | 236 MB (`.venv`) | 410 MB (`target`) | 842 MB (`node_modules`) |
| Command | `pytest -q -x` | `cargo build -q --offline` | `pnpm exec eslint --version` |
| Command in the main checkout | 1.35 s | 0.08 s | 0.53 s |
| Write one edit to the task ref (median of 20) | 21 ms | 22 ms | 29 ms |
| Overlay view: make | 0.019 s | 0.019 s | 0.024 s |
| Overlay view: first command | 1.74 s | 0.97 s | 0.47 s |
| Overlay view: second command | 1.47 s | 0.10 s | 0.45 s |
| Overlay view: disk used | under 1 MB | 133 MB | under 1 MB |
| Checkout view: make | not timed | 0.044 s | 0.38 s |
| Checkout view: first command | fails, no `.venv` | 9.5 s (cold build) | 1.75 s (pnpm installs first) |
| Checkout view: disk used | not timed | 403 MB | 829 MB apparent |
| Clone view | not available on ext4 | not available on ext4 | not available on ext4 |

<details markdown="1">
<summary>How to read the view table</summary>

- An overlay view is made in about 20 ms whatever the size of the dependencies, because nothing is copied. Flask's 494 tests pass in it. The main checkout was clean after every run.
- Cargo rebuilt ripgrep's own crate on the first command in the overlay view, which is the 133 MB. The task had added one file to the package, and no check was made of whether Cargo would also rebuild with no edit at all.
- The checkout view is the worktree-per-agent baseline: it pays the cold build or the install. pnpm's install is quick here only because its store was already warm and it hard-links from it.
- The overlay is mounted on the main checkout's own path, inside the command's mount namespace. An earlier version mounted it elsewhere, and flask's editable install then imported the main checkout's code and not the task's. A clone view on macOS sits at a different path and is expected to have this fault. That is not measured.
- The view table was measured before saving on the way out existed. Measured again with it: overlay views are made in 0.021 to 0.029 s, and the second command takes 1.63 s (flask), 0.12 s (ripgrep) and 0.49 s (vite).
- "Write one edit to the task ref" is the write the tool server makes for an agent with no shell. Edits made inside a view do not use it.
- Inside the overlay's namespace the command runs as user 0, mapped to the real user. The tests also pass when run as an unprivileged user. Tools that refuse to run as root have not been tried.

</details>

### Real agents, both ways

Flask at `49943b5a`, four agents per task, one run each: Claude Code 2.1.332 (Claude Code), model `claude-sonnet-5-5`, quilt 0.1.0 at 678bd22. Each was told its job in plain words and nothing about quilt. Where a merge conflicted or was refused, an agent was asked to settle it. Every turn is recorded with its tokens and tool calls. The [benchmarks page](benchmarks.md) has the method, and the [replays](https://drksci.github.io/quilt/pages/) show every step.

| Task | A worktree per agent | quilt |
|---|---|---|
| Disjoint files | 9 s, 4 agent runs, 12 turns, 413 tokens out, $0.23, 0 conflicting or refused, main line passes | 11 s, 4 agent runs, 15 turns, 469 tokens out, $0.25, 0 conflicting or refused, main line passes |
| Four patches in one file, one changelog | 55 s, 7 agent runs, 30 turns, 2,137 tokens out, $0.53, 3 conflicting or refused, main line passes | 24 s, 4 agent runs, 21 turns, 1,499 tokens out, $0.37, 0 conflicting or refused, main line passes |
| Two agents rewrite one function | 72 s, 7 agent runs, 36 turns, 2,476 tokens out, $0.60, 3 conflicting or refused, main line passes | 39 s, 5 agent runs, 23 turns, 1,348 tokens out, $0.40, 1 conflicting or refused, main line passes |
| A signature changes under another agent's code | 14 s, 4 agent runs, 18 turns, 743 tokens out, $0.29, 0 conflicting or refused, main line FAILS | 34 s, 5 agent runs, 22 turns, 1,067 tokens out, $0.36, 0 conflicting or refused, main line passes |

- All four tasks cost $1.65 with a worktree per agent and $1.39 with quilt.
- In the worktree arm every conflict but one was in the changelog, and an agent took 12 to 23 s to settle each.
- In the last task quilt merged the signature change first and sent the agent whose test used the old signature back with a note. It changed its test, and the main line passed. With worktrees the two merged cleanly and the main line was left failing.
- One harness and one model, on small tasks.

<details markdown="1">
<summary>History of the runs</summary>

This is the fifth run of the benchmark. The second, third and fifth gave the same picture within a few seconds per task. The fourth stopped part-way when one of four parallel `git worktree add` calls failed in the worktree arm; the harness now retries that step and writes results as it goes. The first found two faults, both fixed and tested since: the main checkout was not always brought up to its branch after a merge, and an idle view saw files that other branches had merged as its own untracked files.

</details>

### Scripted agents, both ways

Flask at `49943b5a`, same machine, one run each. These isolate the mechanics from the model.

| Task | A worktree per agent | quilt |
|---|---|---|
| Disjoint files | 3.9 s, 267 MB, 0 conflicting or refused, main line passes | 2.7 s, 1 MB, 0 conflicting or refused, main line passes |
| Four patches in one file, one changelog | 4.2 s, 270 MB, 3 conflicting or refused, main line passes | 4.2 s, 1 MB, 0 conflicting or refused, main line passes |
| Two agents rewrite one function | 4.2 s, 267 MB, 3 conflicting or refused, main line passes | 3.9 s, 1 MB, 1 conflicting or refused, main line passes |
| A signature changes under another agent's code | 4.1 s, 267 MB, 0 conflicting or refused, main line FAILS | 9.4 s, 1 MB, 1 conflicting or refused, main line passes |

- Where quilt is slower: a merge takes 0.2 to 0.4 s against 0.01 s for `git merge`, and in the last task all four merges ran the 494 tests, because a signature had changed on the main line since each branch began.
- The scripted "settle by hand" steps take a fraction of a second. For a person or an agent each is a turn of work, so the count matters and the time does not.
- Set-up for four workspaces with heavier dependencies: ripgrep 33.2 s and 1,616 MB as worktrees, 0.3 s and 1 MB as views; vite 4.5 s and 1,072 MB, against 0.9 s and 1 MB.
- A copied view of flask took 3.0 s and 223 MB to make, and then ran the tests as fast as the main checkout.

### Clone views and hard links

Measured on one Linux machine (6.18.44, 4 cores, a cloud container as root). No Btrfs or XFS exists on its disks, so each was made as a 3 GB image file on the ext4 root, mounted through a loop device (`mkfs.xfs -m reflink=1`, `mkfs.btrfs`). Flask at `49943b5a` with `uv sync`, 8,493 files in `.venv`, run through `scripts/measure-view` (removed) with `pytest -q -x` as the command, on the Python build. "Disk added" is the change in the filesystem's own used space after `sync`, since `du` counts shared blocks twice.

| | XFS (reflink) | Btrfs | ext4 |
|---|---|---|---|
| Checkout with dependencies | 210 MB | 224 MB | 229 MB |
| Overlay: make / disk added | 0.034 to 0.040 s / 6.4 MB | 0.034 to 0.042 s / 6.5 MB | 0.038 s / not read (`du` 6 MB) |
| Clone: make / disk added | 0.78, 0.94 s / 12.8 MB | 0.71, 0.56 s / 25.7 MB | refused, see below |
| Copy: make / disk added | 0.59, 0.77 s / 234 MB | 0.78, 0.85 s / 225 MB | 2.18 s / 233 MB |
| First, second command in a clone | 2.9, 2.4 s and 3.1, 1.8 s | 3.0, 2.2 s and 3.0, 1.9 s | not available |
| First, second command in a copy | 3.3, 1.9 s and 2.9, 1.8 s | 2.8, 1.6 s and 3.5, 1.9 s | 2.8, 1.9 s |

- Two runs on each of XFS and Btrfs. The clone view is a quarter to a fifth of the disk of a copy and not much quicker to make here, because the loop devices sit on a warm page cache.
- The tree walk alone is 0.28 s (XFS) and 0.31 s (Btrfs) for a clone, against 0.50 s and 0.64 s for a copy. A real disk would widen the gap in time, which has not been measured.
- Flask's 494 tests pass in the clone and in the copy on both filesystems, and the main checkout was clean after each run.
- On XFS and Btrfs, the Python build's `pytest tests/test_task.py -k view` ran the clone test that skips on ext4, and it passed. That file is gone; the black-box tests in `tests/conformance/test_cli_views.py` skip a kind of view the machine cannot make, with the reason. The previous `cp --reflink=always` path also passed on both.

<details markdown="1">
<summary>Library against `cp` for the clone</summary>

Three runs each, timing the clone of the installed dependencies.

| Source | `cp -Rp --reflink=always` | Python walk with `reflink-copy` (the Python build) |
|---|---|---|
| `.venv` on XFS | 0.23 to 0.34 s | 0.27 to 0.37 s |
| 10,141 files of `node_modules` | 0.23 to 0.27 s | 0.31 to 0.35 s |
| `.venv` on Btrfs | 0.23 to 0.29 s | 0.28 to 0.34 s |

- The walk is 0.04 to 0.12 s slower and shares the same blocks. It is used because it is one path for every platform, and `cp` does not exist on Windows.
- For the copy tier, `cp -Rp` and the same walk with `shutil.copyfile` were within the noise of each other (1.0 s each on a first run, XFS source).
- The library does not keep modes or times. quilt sets them with `shutil.copystat` after each file and after each directory.

</details>

#### Hard-linking the untracked files instead (not built)

Each case below made a fresh view with `.venv` (flask), `node_modules` (a project with eslint, 88 packages) or `target` (a small Cargo project) hard-linked file by file, with recorded paths rewritten by writing a new file and renaming it over the link. The main checkout's files were hashed (content, mode, time) before and after. Linking flask's 8,493 files took 0.32 s.

| Writes into `.venv`, `node_modules` or `target` | Main checkout changed? |
|---|---|
| `pytest` (494 tests), `python -m compileall -f`, importing flask | no (the `.pyc` files are written to a temporary name and renamed) |
| `uv pip install`, `--reinstall`, a downgrade, `uv pip uninstall`, `uv pip install -e .`, `uv sync`, `uv sync --reinstall` | no (uv unlinks and creates files) |
| `pip install` and `pip uninstall` inside the venv | no |
| `npm ci`, `npm rebuild`, `npm test`, `node` | no |
| `npm install` (even with nothing to do), `npm install PKG`, `npm uninstall` | yes, `node_modules/.package-lock.json` |
| `cargo build`, even up to date | yes, four files under `target/debug/.fingerprint/` |
| `echo >> FILE`, Python `open(f, "w")` or `"a"`, Node `fs.writeFileSync` over a file | yes, the file |
| `touch FILE`, `chmod FILE` | yes, the time or mode of the one shared file |
| `sed -i FILE` | no (renames a new file over it) |

The tools that install dependencies mostly replace files, and the tools that keep records about them (npm, Cargo) or any script that edits a file in place write through the link. Nothing short of a kernel layer (the overlay, or a clone) stops that, and a list of directories to leave unlinked would be code for each language, which the project avoids. So no hard-link tier is built: it would be fast to make and could corrupt the main checkout and every other view.

`uv` takes the same approach for its cache: its documented `link-mode` default is `clone` on macOS and Linux and `hardlink` on Windows, and its documentation (read at docs.astral.sh) says nothing of in-place edits through a link, so it relies on installed files not being edited.

On `wp-secrets-hardening` (WordPress, PHP) the scripted quilt arm used to end with a part never merged and 5 failing tests while its summary said `refused 0 settled 0`. A `#[\SensitiveParameter]` attribute on a parameter is kept as a signature change (a signature is compared as text, and an attribute or decorator is something callers see in some languages), so the fix is in the re-run: the fill that only declared the same names is no longer sent back, the note says its earlier work is on its branch, and the scripted agent applies its share only if it is not there. After the change the dry run merges all four parts, 63 tests pass, and the quilt arm takes 5.7 s (14.0 s before).

### Real tasks in four languages

Thirteen tasks from merged commits in httpx, click, attrs, commander.js, cobra, ripgrep, bat, jq, yt-dlp, black and Git itself are in `scripts/bench_tasks.py`, and each passes `verify`. The dry run of the three that are not Python passed under both tools with no conflict and no refused merge. [Benchmarks](benchmarks.md#tasks-from-other-projects-history) has the figures.

Two things were seen and not acted on:

- On Go, a local variable declaration is listed as a unit of its own.
- A branch that changed only documentation had the check run because the main line's signatures had changed since it began.

### The first real task with real agents, and the rerun with an outline

`httpx-proxy` (httpx `f8981f3d`), four Claude Code agents (Sonnet 5.5), one run of each arm. The benchmark has a method as a variable (`--method`): with `default` neither tool is given the shared seams, and with `outline` both start their agents from the same outline commit.

**Method `default`, before the outline work** (an earlier version of quilt, one run): quilt took 151.8 s against 63.9 s for a worktree per agent, with 2 refused merges, and both passed 76 of 79 withheld tests. The agent on the top-level functions imported `ProxyTypes` before the client's agent had merged it: the check failed and settling took 63 s. A second branch then conflicted in `httpx/_types.py`, because, as far as the log shows, the settling agent had added the alias that another branch was to add. Git takes an identical change once (pinned by a test), so that conflict followed from the first. The plan also merged in a fixed order, so finished branches waited behind the one being settled. This pair was not rerun, for cost, and is not on the replay page.

**Method `outline`, both tools from the same commit.** One orchestrator call wrote the parts and, in a copy of the repository, the shared seams (`ProxyTypes`, the `proxy` parameters, and a stand-in `_get_proxy_map` marked `quilt:patch proxy.map for part-1 generated`). Its diff is the outline. quilt committed it to a plan branch and `git quilt plan` checked it before any part started. The worktree arm committed it to a base branch, made each worktree from it, merged into that branch and merged the branch into main at the end. The quilt arm and the worktree arm each ran once.

| | git worktree | quilt | Who wins |
|---|---|---|---|
| Withheld tests passing | 76 of 79 | 76 of 79 | tie |
| Wall time | 72.2 s | 229.1 s | worktree |
| Merges refused | 0 | 0 | tie |
| Settled by an agent | 0 | 0 | tie |
| Disk added | 94 MB | 3 MB | quilt |
| Agent cost, orchestrator included | $0.64 | $0.83 | worktree |

quilt is within 15% of the worktree time on none of the runs, so `commander-help-groups` and `cobra-completion-desc` were not run. Spent on this task: $1.74 in all, the orchestrator counted once.

Why quilt was slower is in the agents' turn logs, recorded for each step (`turns`, `turn_seconds`, `slowest_tool_seconds`):

- Time per turn was the same in both arms: 2.6 to 3.8 s in quilt, 2.8 to 4.1 s with worktrees.
- Two quilt agents, `part-2` (docstrings) and `part-4` (CLI and docs), each lost 120 s to one test command that did not return before the agent's own 120 s limit. Each had run httpx's test suite while another agent was running it. The suite starts a test server on one fixed port, so a second copy running at the same time hangs. Two `pytest tests/client` run at once outside quilt reproduce it: one finished in 5 s with errors and the other did not finish in 60 s. Nothing in quilt waited on them, and every other fill merged on time.
- That is a clash of two views, and it can equally hit a worktree per agent, where it did not happen in this run because the agents ran their tests at different moments. It is the shared-port gap that `git quilt alone` is for (see the rerun below). One run per arm cannot say how often it happens. The 229 s is therefore not a measure of quilt's own overhead: its merges and checks took 8 s in all.
- The orchestrator took 42 s, against 17 s without the outline: writing the outline took four more turns.
- The replan at 208 s re-ran `part-4` for 17 s and $0.09 for nothing. The test that decides whether a fill uses a changed signature counted the words `get` and `request` in the changelog and the documents that `part-4` edited. It now counts only files that hold functions. The identity prototype's `affected()` (`src/quilt/identity.py`, removed with the Python build; nothing called it) would have decided the same on that case (it reads the same added words, and reported `get()` and `request()` as mentioned by the branch), so it does not remove this fault on its own.

**Rerun of the quilt arm with `git quilt alone`, one run.** Only the quilt arm was run again (`bench_real.py httpx-proxy --tool quilt --method outline --reuse`), from the same orchestrator call and outline as above, charged to it as before. The worktree arm was not rerun. Every quilt agent was given `docs/llms.txt` as its instructions (`--append-system-prompt`, with `git-quilt` on its `PATH` so that `git quilt` works as the page says), so the guidance reached it as a real agent gets it. The four agents cost $0.54 (the table's $0.73 counts the orchestrator's $0.19 again).

| | git worktree | quilt, first run | quilt, this run |
|---|---|---|---|
| Withheld tests passing | 76 of 79 | 76 of 79 | 76 of 79 |
| Wall time | 72.2 s | 229.1 s | 791.4 s |
| Merges refused | 0 | 0 | 0 |
| Settled by an agent | 0 | 0 | 0 |
| Agent cost, orchestrator included | $0.64 | $0.83 | $0.73 |
| Disk added | 94 MB | 3 MB | 41 MB |
| Dependencies installed | 4 times | never | never |

quilt loses on wall time and on cost, and ties on tests and on refused merges. It did not win on any measure that was timed, and one run cannot say how large the gap is.

This run did not test `alone`, because no agent used it. The prompt of each agent named the test command (`.venv/bin/python -m pytest ...`), and the two agents that ran tests (`part-1` and `part-4`) ran that command, in the view and not through `git quilt alone`, though the page said to run tests that way. The other two ran none. What happened instead:

- Step timings: the outline check 0.8 s; the four fills 15.1 s (`part-3`, 4 turns), 19.8 s (`part-2`, 5 turns), 41.8 s (`part-1`, 8 turns) and 745.0 s (`part-4`, 9 turns); the merges 1.2, 1.1, 1.1, 1.5 s and the plan's merge 1.4 s; the final check 2.5 s. The orchestrator's 42 s and 8 turns are the earlier call's. quilt's own steps took 8 s in all.
- One test command stalled. `part-4` ran `pytest tests/test_main.py` 20 s in, while `part-1` was running httpx's tests, and the command did not return within the agent's 120 s limit, so Claude Code moved it to the background. The agent finished its work and gave its answer at 149 s. Claude Code then waited for the abandoned test command, and exited at 745 s, so the step took five times as long as the agent's work. As far as the log shows, the other agent's test run held the port, as in the first run.
- That the clash is a shared port, and that `alone` removes it, was checked without a model on the same repository (the outline commit, 322 tests in `tests/test_main.py` and `tests/client`), by starting two runs at once. Plain, one run finished in 4.9 s with 30 failures and the other did not return in 60 s. With `git quilt alone`, both finished in 3.7 s and 4.2 s, with the same 33 failures. A single run alone has 3 more failures than a single plain run, `test_sync_proxy_close` and the two async ones: they fetch `http://example.com` through a proxy that the sandbox provides, and in a private network they fail with `Temporary failure in name resolution`. That is the case the `--shared` advice is for. Those three tests fail on the outline whichever way they are run in a machine with no outside network.

After this run quilt was changed so that nothing needs asking for: every command in a view gets a localhost of its own ([measured](#private-ports-in-a-view-measured)), and `docs/llms.txt` now says to run tests as usual. That has not been measured with agents. A second run of the quilt arm would cost about $0.55 in agent time. Until it is made, the claim that private ports remove the 120 s stalls in a real run is not shown; what is shown is the two-run test above, and that agents told to use `alone` did not.

Where the time and cost went, by phase. Each figure is the sum over the steps of that phase, so steps that ran at once add up to more than the wall time. The merge column includes the check that ran inside the merge. The table is computed from `docs/pages/results-real.json` and `results-live.json` by `scripts/bench_phases.py`, and a test fails if it is not what the script prints.

| Run | Tool | Wall | orchestrate | workspace or view | outline and its check | fill | merge, with its check | settle | final check | Cost |
|---|---|---|---|---|---|---|---|---|---|---|
| httpx-proxy | git worktree | 72 s | 42 s, $0.19 | 4 s | 0 s | 94 s, $0.46 | 0 s | - | 3 s | $0.64 |
| httpx-proxy | quilt | 791 s | 42 s, $0.19 | - | 1 s | 822 s, $0.54 | 6 s | - | 3 s | $0.73 |
| fills | git worktree | 55 s | - | 2 s | 0 s | 50 s, $0.29 | 0 s | 40 s, $0.24 | 2 s | $0.53 |
| fills | quilt | 24 s | - | - | 0 s | 71 s, $0.37 | 2 s | - | 2 s | $0.37 |
| collision | git worktree | 72 s | - | 2 s | - | 58 s, $0.33 | 0 s | 55 s, $0.27 | 2 s | $0.60 |
| collision | quilt | 39 s | - | - | - | 54 s, $0.31 | 4 s | 18 s, $0.09 | 2 s | $0.40 |
| disjoint | git worktree | 9 s | - | 3 s | - | 29 s, $0.23 | 0 s | - | 2 s | $0.23 |
| disjoint | quilt | 11 s | - | - | - | 35 s, $0.25 | 1 s | - | 2 s | $0.25 |
| signature | git worktree | 14 s | - | 2 s | - | 46 s, $0.29 | 0 s | - | 1 s | $0.29 |
| signature | quilt | 34 s | - | - | - | 61 s, $0.36 | 8 s | - | 2 s | $0.36 |

The worst thing on the table is agent time in `fill`, which plain code cannot shorten (here, two 120 s stalls), then the orchestrator.

Merges that wait on a check are handled without an agent, in this order: a check that fails after a clean merge parks the fill and merges it again once the others have; an identical change on two branches is taken once by Git; and a conflict in the loose text of a code file (imports, for example) is left to whoever settles it, because taking the union of both sides would sometimes duplicate a line that a check does not see.

### WordPress: seven real changes, both ways

<picture><source media="(prefers-color-scheme: dark)" srcset="img/wpdisk-dark.svg"><img alt="Disk added by four agents on seven WordPress changes. A worktree each adds 341 to 583 MB. quilt adds 1 MB." src="img/wpdisk-light.svg" width="100%"></picture>

Seven changes from the history of [WordPress](https://github.com/WordPress/wordpress-develop) (6,989 files), three of them security fixes. Each is loaded at its parent commit and split into four parts by file. No model runs: each part applies its share of the change's own diff, so the figures are the tools' own cost. One run each, on 28 November 2026, 4 cores, PHP 8.3, MariaDB over a Unix socket with a database per branch. The data is `docs/pages/results-wordpress.json`, and `scripts/bench_real.py KEY OUT --dry-run --n 4` repeats a row.

| Change | Withheld tests passing, both tools | Disk, worktrees | Disk, quilt | Time, worktrees | Time, quilt |
|---|---|---|---|---|---|
| [one careful helper for stripping script tags](https://github.com/WordPress/wordpress-develop/commit/8c0adc93) | 207 of 207 | 414 MB | 1 MB | 4.0 s | 2.8 s |
| [three gaps in the Secrets API](https://github.com/WordPress/wordpress-develop/commit/9f50c08c) | 63 of 63 | 583 MB | 1 MB | 5.4 s | 5.4 s |
| [bcrypt for passwords, BLAKE2b for keys](https://github.com/WordPress/wordpress-develop/commit/f444639e) | 195 of 195 | 490 MB | 1 MB | 5.9 s | 2.7 s |
| [one public answer to 'does this theme have a theme.json'](https://github.com/WordPress/wordpress-develop/commit/6a9e92dc) | 20 of 20 | 341 MB | 1 MB | 6.6 s | 2.2 s |
| [abilities declare the capabilities they need](https://github.com/WordPress/wordpress-develop/commit/1881d63d) | 180 of 180 | 543 MB | 1 MB | 6.3 s | 3.0 s |
| [unicode email addresses](https://github.com/WordPress/wordpress-develop/commit/2001ef14) | 300 of 300 | 524 MB | 1 MB | 5.5 s | 3.1 s |
| [revisions and autosaves for templates in the REST API](https://github.com/WordPress/wordpress-develop/commit/1f51e1f4) | 22 of 22 | 414 MB | 1 MB | 5.2 s | 2.6 s |

Both tools accepted every merge and left every part merged. Setting up each worktree took 1.8 to 4.4 s across the seven (1.8 to 2.0 s in the first row); a view needs no set-up. The hero picture is drawn from the first row by `scripts/hero.py`.

One of these, the script-tag helper, was also run once with four real agents (Claude Code, Sonnet 5.5). That run is not counted as a result, because the benchmark was at fault twice: the request did not name the function the withheld tests call, so both tools ended with the same 7 of 207 tests in error, and the plan's check pointed at a test file the agents are not given, so quilt's plan stopped at the outline and the parts were merged one by one. Both faults are fixed in `scripts/bench_tasks.py`. What that run did measure: 512 MB added by the worktrees against 2 MB, 92.5 s against 93.8 s, and $0.62 against $0.81. It has not been run again.

### A view's size, two ways of reading it

The view table above reads the filesystem's used space before and after, which gives about 6.4 MB for an overlay view on flask. `du` on the same kind of view, after flask's 494 tests ran in it, gives 76 KB: one `.pytest_cache` and the view's records. The benchmark reports `du`, rounded up to 1 MB, for both tools. What the other 6 MB is has not been traced.

## Limits

What is not built, what has not been verified, and where the survey is unreliable.

### Not verified

| What | State | What to do |
|---|---|---|
| `clone` view on macOS and Windows | Run only on Linux | See below, after this table |
| The test suite on macOS | Passes in CI; nobody has used quilt on a Mac | The `macos` job in `.github/workflows/check.yml` builds the binary and runs the black-box suite on a GitHub-hosted Mac on every pull request, and it passed on the commit that became 0.1.1. The overlay view is Linux only, so its tests skip there, and the job's log lists each skipped test with its reason. Nothing has been measured on a Mac. |
| Native Windows | Not run | `git quilt` starts commands with `sh` and takes file locks with `fcntl`, so it refuses to run there and says to use WSL 2. No ReFS or Dev Drive was available |
| WSL 2 | Read from source, not run | See below, after this table |
| Clone view on very large trees | Measured to 10,141 files | The clone view is made one file at a time. Only 10,141 files (`node_modules`) were measured, and not the 100,000 that some trees hold |
| Path rewriting | One case | Beyond one case, an editable Python install in flask's virtual environment |
| Other harnesses and models | Not run | Any harness other than Claude Code, and any model other than Sonnet |
| A merge under a running overlay view | Not verified | What an overlay view with a command running sees when a merge updates the main checkout's files beneath it. The kernel documentation calls this undefined. An idle view is put right on its next use, which is tested |
| Private ports in a view | Partly | Run on Linux as root and (with `/dev/net/tun` opened) as a non-root user, on one `passt` version (Feb 2024). Not run on macOS (falls back), against a real systemd-resolved, with a newer `passt`, or under an AppArmor profile that limits user namespaces. Connections to a host loopback service that is not named are refused, and Unix sockets in the abstract namespace (some X11 and D-Bus set-ups) are not shared; IPv6 is not passed through |
| `gh` inside a view | Not run | `git push` to a local remote was tested, and `gh` was not run |
| Large repositories | Not verified | `status` on a repository with more than about 3,000 tracked files (views were measured on vite, which has 3,023), and views and `status` with many old branches |
| Two commands at once in one branch's view | Not verified | An overlay's written layer cannot be shared by two mounts |
| Unusual repositories | Not verified | Submodules, sparse checkouts, branch names containing a slash, and a main checkout with uncommitted changes |
| A merge into the main line under running overlay views | Not verified | A plan with no plan branch merges each fill into the main line while others run; in one test the main checkout changing under a running view made the view's save fail (`unable to stat`). A plan with a plan branch does not touch the main checkout until its last merge. Use a plan branch |
| Locks under real concurrency | Not verified | Creating a ref is atomic; the check for a covering lock is a read before the write |
| The tool server against a real harness | Not verified | It has answered hand-written requests only |
| Building from source (`cargo install --git ...`) | Not run against the published repository | `cargo install --path .` was run in a checkout. It compiles the release profile, which took about 2 minutes on a 4-core machine |
| Whether an agent given only that page uses quilt correctly | Not verified | |
| `git quilt hook` under a real agent | Not verified | Run by hand and by the tests with the JSON Claude Code documents for a tool hook; no agent session has run with it configured |
| The site as GitHub Pages serves it | Seen in part | The install script and `llms.txt` are fetched from the live site by the install lines and the `smoke` workflow. The replay page and the other pages were opened from a local server and a local Jekyll build |

The `clone` view has run only on Linux: XFS and Btrfs images on loop devices in one cloud container (see [Clone views and hard links](#clone-views-and-hard-links)), and its test skips on ext4. It has not run on APFS on macOS, nor on ReFS on Windows. The library's own documentation says its Windows implementation "is currently untested and probably buggy". On a Mac, build the binary and run the view tests, and read the skip reasons:

```bash
cargo build
uv run pytest -q -rs tests/conformance/test_cli_views.py   # the clone case must pass and not skip
```

Timing each kind of view on a Mac needs a new script: the one that did it for Linux was removed with the Python build.

WSL 2: the Microsoft kernel configuration for the 6.6 and 6.18 branches sets `CONFIG_USER_NS=y` and `CONFIG_OVERLAY_FS=y`, so the overlay view should work as on Linux. That is read from the source, not run.

- The Microsoft documentation advises keeping files in the Linux filesystem and not under `/mnt/c` for speed.
- quilt prints that advice when the checkout is under `/mnt` in WSL and the view falls to a copy.
- On a Windows machine, from a repository in the Linux home directory, run `git quilt run probe --tier overlay -- true` and check that it succeeds.

### Not built

- Regenerating a derived file at merge. A lockfile that conflicts is refused with the advice to regenerate it with the project's own tool and name the file; quilt does not run the tool.
- A rule for formatting. A signature is compared as text, so a formatter that only re-indents or re-wraps signatures counts as a signature change: the check runs, a plan sends fills back, and the overlap is marked as a collision where two branches both reformat. The merge message says that layout counts. Nothing was measured to say how often this happens, so no format rule is built (scenario 15).
- Packages a branch installed in its own view. The merge check runs in a fresh view of the merged result, which has the main checkout's installed packages and not the branch's, so a branch that added a dependency fails the check with `--always` or after a signature change; the message says to install it in the main checkout and merge again. A real fix needs quilt to know the install step: a `setup` command in the repository or the plan, run in the check's view (and in the main checkout after the merge), or the branch's installed files carried over, which would put its ignored files in the main checkout. Neither is built (scenario 13).
- Merging the loose text of a code file (an import block) as a set. Only whole list files are. `status` no longer says such additions commute: it asks Git what the merge will do.
- Saving at intervals during a long session. Work is saved when the command ends.
- A check that a branch filling a patch changed only what was assigned to it.
- Adding or dropping patches while a plan runs. A stopped plan is resumed by running it again, which skips fills already merged into the plan's branch; a fill that finished but had not merged when the plan stopped is run again.
- A way for a planning loop to wait for a merge or a released lock without polling.
- Replay and live-run benchmarks.
- Anything for more than one repository.
- A hard-link tier for views (see [Hard-linking](#hard-linking-the-untracked-files-instead-not-built)).

### Known gaps in the survey

- A commit's shape is read from syntax. A body that changes behaviour others rely on counts as filling a body.
- The list rule compares sets of lines. Two entries added at the same position commute in the survey, and a real merge has to order them.
- Derived files are recognised by the `linguist-generated` attribute, a generator's notice in the first five lines, or a lockfile name. Others (`go.sum`, an unmarked `package.json` companion) are read as lists. A hand-written file whose opening lines say "do not edit" is read as derived.
- The one rule finds functions in some markup. reStructuredText directives have a name and a body, so a changelog can count as having units.
- Neighbouring commits by one author count as collisions.
- Renames are read as a removal and an addition.

## Open decisions for the owner

| Decision | Notes |
|---|---|
| The licence | Currently MIT |
| The name | `quilt` is also the name of a long-standing patch-management tool, which a `git quilt` command invites confusion with. `polycode` was suggested. Whether that or another name is free on GitHub and PyPI has not been checked. A rename touches the repository, the package, the command and every address in the docs, so it is better done once, on its own |

## Next

Before the list: the pictures other than the hero and the request, and the scenario runs, were drawn from a small Python project and from httpx. Porting the four toy scenarios to WordPress (PHP, PHPUnit, MariaDB) and redrawing them is the work that removes the last of those; until then the README and the pages cite the [scenarios page](scenarios.md) for conflicts and broken callers, and not a WordPress run.

1. **next** Run the black-box suite on macOS and read the `macos` job's log, so that the clone view has run, then time how long each kind of view takes to make there with `git quilt run BRANCH --timing --tier KIND -- true`.
2. Widen the benchmark: more agents than Claude Code, methods layered on the agent, other ways of sharing a repository as arms, and a prompt of the user's own on a repository of their own. The agent and the method are tables of adapters with one entry each so far.
3. Find out what a live overlay view sees when the main checkout changes beneath it, and decide how the main checkout follows a merge.
4. Replay harness: real commits through views and `merge` in shuffled orders. It measures where Git's merge refuses changes to different functions, which decides whether a finer merge is needed.
5. Regenerate derived files at merge, lockfiles first.
6. Live-run harness and the first task, comparing serial, a worktree per agent, an uncoordinated shared tree, and quilt.
7. Run real agents on the WordPress changes in both methods, more than once, so that a stall such as the shared test port can be told from quilt's own cost; then the other real tasks (`commander-help-groups`, `cobra-completion-desc`). The earlier real-agent runs (httpx, and the small Python project) are kept below as history.
8. Build the graph of changes (signatures, bodies, list entries and files as nodes, "uses" as edges) as one explicit module. The rules apply it implicitly today, through the unit finder, the kind rules and the merge.
9. Run the quilt arm of a real-agent task once more, now that every command in a view has private ports with no wording to follow, to see whether the 120 s stalls go (the stalls were seen on httpx). Offer `alone` as an option of the MCP `quilt_run` tool (not built).
