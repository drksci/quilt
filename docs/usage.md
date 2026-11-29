# Usage

How to install quilt, run a first branch, and use each command, with its real output. Each agent works on its own branch in a view: a private layer over the repository that holds only what that agent changes, with the installed dependencies already there. An agent reads [llms.txt](llms.txt) instead.

## Install

quilt is one binary, `git-quilt`, written in Rust. It needs Git. The latest release has ready-built binaries for Linux and macOS, on x86-64 and ARM.

```bash
curl -fsSL https://drksci.github.io/quilt/install.sh | sh
```

That puts `git-quilt` in `~/.local/bin`, and Git finds it as `git quilt`. To run it without installing, use `npx -y github:drksci/quilt` (or `bunx`) in place of `git quilt`: it fetches the same binary on first use and keeps it in `~/.cache/quilt`.

On any other machine, build it from source. `cargo install --git https://github.com/drksci/quilt` gives the same `git-quilt` binary. Put it on your `PATH` and Git finds it as `git quilt`.

## A first run

In any repository, on its main branch, run a command on a new branch, check what is in flight, then merge it. Here the command appends a line to a file; in practice it is an agent.

```console
$ git quilt run fix-login -- sh -c "echo '# note' >> src/search.py"
$ git quilt status
main  a5b71c9f
└─ fix-login  1 edit, 1 file, idle 0 s, view: overlay
       list    src/search.py::<top>

no two branches change the same file or function
$ git quilt merge fix-login
Merged 'fix-login' into main as aebde34b. No tests needed: no signature changed.
```

The branch is made if it is new. When the command ends, quilt commits whatever it left to that branch.

## Commands

| Command | What it does |
|---|---|
| [`git quilt run BRANCH -- COMMAND`](#run-a-command-or-an-agent-on-a-branch) | Runs a command or an agent on a branch. `--merge` merges when it succeeds |
| [`git quilt alone -- COMMAND`](#private-ports-in-a-view) | Runs a command with a private `localhost` and no outside network. `run BRANCH --alone` does the same on a branch. A command in a view has a private `localhost` already, and keeps the network; `--shared` turns that off |
| [`git quilt switch BRANCH`](#run-a-command-or-an-agent-on-a-branch) | Opens a shell on a branch, made if new. `--from OTHER` starts it from another branch |
| [`git quilt status`](#see-what-is-in-flight) | Shows branches in flight, overlaps, patches and locks. `--json` gives data, and `--watch` shows it again every two seconds at a terminal |
| [`git quilt merge BRANCH`](#merge-a-branch) | Merges into the branch it started from, or the main line. `--check COMMAND`, `--always`, `--no-check`, `--shared` |
| [`git quilt plan FILE`](#plan-a-change) | Checks the outline, fills the patches in parallel, merges |
| [`git quilt assign --for BRANCH PATH...`](#assign-a-function-or-lock-a-file) | Gives files or functions to one branch |
| [`git quilt pin FILE...`, `hook`](#pin-what-a-branch-starts-changing) | In a view, assigns to the branch the functions those files have just changed |
| [`git quilt lock PATH...`](#assign-a-function-or-lock-a-file) | Keeps every branch from merging a change to a file, a directory or a function |
| [`git quilt locks`, `unlock`](#assign-a-function-or-lock-a-file) | Lists and releases locks and assignments |
| [`git quilt clean BRANCH`](#clean-up-a-view) | Deletes a branch's view. The branch stays |
| [`git quilt brief`](#brief-an-agent-and-look-around) | Prints a briefing for an agent, built from what the repository already has |
| [`git quilt init`](#brief-an-agent-and-look-around) | Reports what quilt found in the repository. Writes nothing |
| [`git quilt survey`](#brief-an-agent-and-look-around) | Reports how the repository's own history collides |
| [`git quilt units FILE`](#see-what-quilt-finds-in-a-file) | Lists the units quilt finds in one file. `--json` gives data |
| [`git quilt mcp`](#serve-quilt-to-an-agent) | Serves the same functions as tools over the Model Context Protocol |

## Run a command or an agent on a branch

`run` starts a command on a branch, in that branch's view. Start as many as are wanted at once, each on its own branch and at the same path.

```bash
git quilt run fix-login -- claude        # an agent on its own branch
git quilt run add-search -- codex        # another, at the same time
git quilt switch fix-login               # or a shell on a branch
```

<picture><source media="(prefers-color-scheme: dark)" srcset="img/views-dark.svg"><img alt="Four agents work at the same time, each in its own thin layer over the one repository, each filling one function and seeing the others as open patches." src="img/views-light.svg" width="100%"></picture>

The agent edits files and uses `git` as it normally would. The main checkout is not switched or written to.

When the command ends and standard output is a terminal, `run` prints one line saying what was saved to which branch: `git quilt: saved to 'fix-login': 2 files changed (src/auth.py, tests/test_auth.py). Merge it with `git quilt merge fix-login`.` Into a pipe, and for an agent's captured output, it prints nothing, so a command's output stays clean to read as data.

A run that changed nothing on a branch it made leaves nothing: no branch and no view. A person at a terminal is told (`git quilt: nothing was saved to 'x', so its branch and view were not kept.`); a pipe gets nothing. A branch that already existed, or that the command committed to, is kept.

`run` and `switch` take a few more flags:

| Flag | What it does |
|---|---|
| `--from BRANCH` | Starts a new branch from that branch, not the main line |
| `--tier overlay\|clone\|copy\|checkout` | Picks the kind of view. The default is the finest the machine supports: `overlay` on Linux, then `clone` (APFS, Btrfs, XFS), then `copy`. `checkout` shares no dependencies and is used only when asked for |
| `--timing` | Reports how long the view took to make |
| `--alone`, `--shared` | A private `localhost` with no outside network, or the machine's own ports. See [private ports](#private-ports-in-a-view) |

With `--merge`, the branch merges as soon as the command succeeds:

```console
$ git quilt run c4 --merge -- sh -c "echo z > new.txt"
Merged 'c4' into main as 146754e2. No tests needed: no signature changed.
```

## Private ports in a view

<picture><source media="(prefers-color-scheme: dark)" srcset="img/ports-dark.svg"><img alt="With a worktree each, two agents share one port and the second run waits or fails. With quilt each command has a localhost of its own." src="img/ports-light.svg" width="100%"></picture>

Two agents that run the same test suite at once clash when the suite binds a fixed port, such as 8000 on `localhost`. A view holds files, not ports, so it does not prevent that on its own. So every command that runs in a view (`run`, `switch`, a plan's fills) runs in a network of its own: `127.0.0.1` is private to the command, and the machine's outside network is still reached. Nobody has to choose anything.

```console
$ python3 serve.py            # a test server on the machine holds port 8765
$ git quilt run a -- python3 serve.py
bound ok
$ git quilt run a --shared -- python3 serve.py
OSError: [Errno 98] Address already in use
$ git quilt run a --timing -- true
git quilt: overlay view reused
git quilt: commands get private ports (pasta) and the outside network
```

This is done with `pasta`, from the `passt` package (`apt install passt`, `dnf install passt`). It needs no privilege. quilt checks, once per process, that `pasta` really gives the command a network of its own and leaves Git working on the repository, and that it prints nothing; if not, ports are shared and the note below appears. It adds about 0.15 s to each command (see [status](status.md#private-ports-in-a-view-measured)). What the command sees:

- Its own `127.0.0.1`. Nothing it binds can be reached from the machine or from another view, and a port the machine holds does not stop it binding that port.
- The machine's addresses, routes and name servers, so the outside network and DNS work. A name server on loopback, such as systemd-resolved's `127.0.0.53`, is passed through to the machine's own.
- Not the machine's own loopback. Two kinds of service on it are still reached, at the same port on the command's own `127.0.0.1`: the proxy named by `HTTPS_PROXY`, `HTTP_PROXY` or `ALL_PROXY` (either case) when it is on loopback, because an agent's own traffic may depend on it, and any ports named in `QUILT_HOST_PORTS`, a comma-separated list that may hold ranges. Nothing else on the machine's loopback is reachable, so a database there needs its port named:

```console
$ QUILT_HOST_PORTS=5432,6379 git quilt run a -- pytest
```

`--shared` on `run` and `switch`, and `shared = true` at the top of a plan file, give the command the machine's own ports instead. They also stop the note below.

Where this cannot be done (`pasta` is not installed, this is not Linux, the kernel refuses a user namespace, or `pasta` finds no network to copy, as on a machine that is offline), the command runs as before, with the machine's ports, and quilt says so once for the process and says what would fix it. It never fails a command for that:

```console
$ git quilt run a -- python3 serve.py
git quilt: ports are shared here (`pasta` is not installed), so two views that bind the same port at once will clash. Install passt, which provides `pasta`, to give each view its own localhost, or pass --shared to stop this message.
```

`git quilt status` and `git quilt init` say which applies (`view: overlay, private ports`, and a `ports` line). Abstract Unix sockets (some X11 and D-Bus set-ups) belong to a network namespace, so a command cannot reach the machine's; named sockets under a path are unaffected. Only IPv4 is passed through.

### Run tests alone

A test run seldom needs the outside network, and a run with none cannot fail for want of one that is slow or missing. `alone` runs one command in a network with nothing outside it: `127.0.0.1` is private and there is no route out.

```console
$ python3 serve.py            # another agent's test server holds port 8765
OSError: [Errno 98] Address already in use
$ git quilt run a --alone -- python3 serve.py
bound ok
$ git quilt alone -- python3 serve.py       # the same, from inside a view
bound ok
```

`git quilt alone -- COMMAND` works inside a view, where an agent already is, and anywhere else. `git quilt run BRANCH --alone -- COMMAND` does the same on a branch. `--alone` and `--shared` together are refused. The command's output and exit status are its own.

Every check quilt runs is a test run, so it runs alone by default: the check in `git quilt merge`, and the plan's check on the outline and on each merge. A check that needs the network is run with `git quilt merge BRANCH --shared`, or `shared = true` at the top of the plan file. If a check fails in a way that suggests it needed the network (a host that does not resolve, a refused connection to an address that is not local), the message says so:

```console
$ git quilt merge s2 --check "pytest -q"
git quilt: 's2' merges cleanly, and the check `pytest -q` then fails, so nothing was merged.
Temporary failure in name resolution
Fix it on the branch: bring it up to date with `git quilt run s2 -- git merge main`, run the check there, and merge again. The check ran with a private network, and its output suggests it needed the outside one. Run it with the network: `git quilt merge s2 --shared`.
```

Where a private network cannot be made, because this is not Linux, `unshare` is missing, or the kernel refuses a user namespace, the command runs as it would without `--alone`, and quilt says so once:

```console
$ QUILT_NO_ALONE=1 git quilt alone -- python3 serve.py
git quilt: ports are shared here (QUILT_NO_ALONE is set), so this ran without a private network. Two commands that bind the same port at once will clash.
```

`QUILT_NO_ALONE=1`, as above, makes quilt treat a private network as unavailable, for `alone` and for views alike. It exists to test that fallback. Another reason reads, for example, `the kernel refused a new network namespace (...)`.

## See what is in flight

<picture><source media="(prefers-color-scheme: dark)" srcset="img/inflight-dark.svg"><img alt="Real output of git quilt status when two branches change one function: the overlap is marked and named." src="img/inflight-light.svg" width="100%"></picture>

`status` lists each branch, what it changes, and where two branches change the same thing.

```console
$ git quilt status
main  aebde34b
├─ a  1 edit, 1 file, idle 0 s, view: overlay
│      list    src/search.py::<top>
└─ b  1 edit, 1 file, idle 0 s, view: overlay
       list    CHANGES.md::<top>

no two branches change the same file or function
```

`list ...::<top>` in a code file is the file's loose text: every line outside a function, method or class (imports, or a line added after a class body, as at the end of a PHP file), which is treated as a list of lines and not as code, as the design page describes under [kinds of file](rules.md#kinds-of-file).

When two branches change one function, the overlap is marked:

```console
$ git quilt status
main  24d4cf78
├─ c1  1 edit, 1 file, idle 1 s, view: overlay
│    ! code    src/search.py::clamp
└─ c2  1 edit, 1 file, idle 1 s, view: overlay
     ! code    src/search.py::clamp

overlaps
  ! src/search.py::clamp  c1, c2  collide
```

Each overlap says what the merge will do. A changelog or a list file merges as the union of both sides (`entries commute`) and a lockfile is regenerated, not merged. For the loose text of a code file (its imports, or functions added at the end) and for a file one branch renames while another edits it, quilt asks Git, which will do the same at merge time: `collide`, `merge is clean, as the edits are apart` or `merge follows the rename`. A branch that an agent makes for itself inside its view (`git branch spare`) is part of that agent's work and is not shown as another agent.

A branch with no commit of its own yet and a command in its view is shown as `NAME  nothing saved yet: a command is running in its view, or was cut off.` If the command was cut off (quilt itself was killed), `git quilt run NAME -- true` saves what it wrote ([test](https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_views.py)).

`git quilt status --watch` shows the same report again every two seconds at a terminal, until it is interrupted ([test](https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_basics.py)).

A branch that has fallen behind the branch it started from (for example a fill, after another fill merged into the plan's branch) is compared with what that branch has gained since, so the overlap shows before the merge refuses. A branch that the main line has moved past shows `2 behind`. `git quilt status --json` has the same as data, including each branch's open patches under `patches` and what the merge will do about each overlap under `verdict`. Functions assigned to a branch are listed under `patches`.

## Merge a branch

<picture><source media="(prefers-color-scheme: dark)" srcset="img/bodies-dark.svg"><img alt="A branch that only fills a body merges into the main line at once, with no checks, because no signature changed." src="img/bodies-light.svg" width="100%"></picture>

`merge` brings a branch into the branch it started from, or the main line, and removes its view. It runs the repository's check command first only when a function's signature changed.

```console
$ git quilt merge b
Merged 'b' into main as 24d4cf78. No tests needed: no signature changed.
```

If the main line has moved on in the same place, the branch is out of date. quilt says how to update it:

```console
$ git quilt merge c2
git quilt: 'c2' and main both changed: src/search.py.
Bring the branch up to date with `git quilt run c2 -- git merge main`, settle the conflicts there as in any Git merge and commit, then merge again.
```

A list file that both branches changed, such as a changelog, merges as the union of both sides without any setting, and only a file that truly conflicts is reported. If quilt refuses on another file, the message names the list file as well, because `git merge` in the view stops on it too: keep every line from both sides there. When each branch changed different functions of one file but on neighbouring lines (two stand-ins with no line between them), Git reads one change and conflicts. The message says so. A blank line between two stand-ins avoids it. quilt does not merge such a file by function, since putting a file back together from its pieces is where a mistake would be silent.

Two branches that both changed a lockfile (`uv.lock`, `package-lock.json`) cannot be settled by hand. The message says to bring the branch up to date, regenerate the file there with the project's own tool, commit and merge again.

If the main checkout has local edits to a file the merge changes, `merge` refuses before it starts and changes nothing, as Git does:

```console
$ git quilt merge a
git quilt: 'a' was not merged: /path/to/repo has local changes to CHANGES.md, which the merge also changes. Nothing was merged. In /path/to/repo, commit them or put them aside with `git stash`, then run `git quilt merge a` again. `git stash pop` brings put-aside changes back.
```

Local edits to other files do not stop a merge, and are left as they are.

When a check runs, the message says why: `it changes clamp()` means the text before the function's body changed. Filling a patch (replacing its stand-in body and deleting its `quilt:patch` line) is a change of body, wherever the marker stands, so it merges with `No tests needed`. The text is compared as it is, so a formatter that only re-indents a signature counts as a change too. When that is all that changed, the message says `Only the layout of a signature changed`. There is no rule for formatting yet (see [status](status.md#not-built)).

When a check fails, the last lines of its output are shown, in `merge` and in every step of a `plan`. If the output or the exit status shows that the check command itself could not start (exit 126 or 127, `command not found`, `not found`), the message says the check command failed to run, not the code, and what to try: run it by hand in the main checkout, install what it needs there, or name another with `--check COMMAND` (`check` in a plan file).

A check that fails with `No module named ...` (or the same in another language) usually means the branch installed a dependency in its own view. The check runs in a fresh view of the merged result, which has the packages installed in the main checkout and not the branch's. Install the dependency in the main checkout with the project's own command, then merge again.

The first branch to merge wins. A branch that still has an open patch assigned to it is refused:

```console
$ git quilt merge a
git quilt: 'a' was to fill src/search.py::clamp and has not changed it. Fill what was assigned, or release it with `git quilt unlock --for a` if it is no longer wanted.
```

| Flag | Effect |
|---|---|
| `--check COMMAND` | Uses this check command in place of the one found |
| `--always` | Runs the check even if no signature changed |
| `--no-check` | Merges without running the check |
| `--shared` | Runs the check with the outside network and the machine's ports, not [alone](#run-tests-alone) |

## Plan a change

<picture><source media="(prefers-color-scheme: dark)" srcset="img/patches-dark.svg"><img alt="A file as four patches. Each is a function signature, a quilt:patch comment naming the branch that will fill it, and a stand-in body." src="img/patches-light.svg" width="100%"></picture>

`plan` lays a change out as patches, gives each to its own branch, runs them at the same time and merges the result.

A patch is a function with its final signature and a stand-in body, marked with a `quilt:patch` comment. Here a patch is a piece of the change, as in a patchwork quilt, not a diff file. Each patch is one agent's task.

The usual order is outline first. Whoever splits the work (a person, or an agent) commits the shared seams to the plan's branch: the new types, the signatures, and a working stand-in for each function, each marked `quilt:patch ID for BRANCH`. Then the plan file names that branch and the fills:

```toml
name = "search"                          # the plan's branch, which already holds the outline
check = "pytest -q"                      # the check command

[[fill]]
branch = "search-index"                  # the marker `quilt:patch search.index for search-index` names this branch
run = "claude -p \"$QUILT_PROMPT\""
prompt_file = "prompts/index.md"         # the prompt, read from a file, so it needs no quoting here

[[fill]]
branch = "search-query"
patches = ["search.query"]               # or list the patches, if the markers do not name a branch
run = "claude -p 'Fill in query in src/search.py. {note}'"
```

Run it:

```console
$ git quilt plan search.toml
  start  took    step      branch
    0.0s   0.0s  outline   search
                           The outline on search has 2 patches, each with a fill.
    0.0s   4.1s  check     search
                           The outline passes the check (`pytest -q`).
    4.1s  21.3s  fill      search-index
   25.5s   0.4s  merge     search-index
                           Merged 'search-index' into search as 49a9c8e5. No tests needed: no signature changed.
    4.1s  30.2s  fill      search-query
   34.4s   0.5s  merge     search-query
                           Merged 'search-query' into search as 5b1a02c1. No tests needed: no signature changed.
   34.9s   3.8s  merge     search
                           Merged 'search' into main as a88e6eea. Tests passed first (`pytest -q`): asked for.

Every step succeeded.
```

A plan is done only when every fill has merged. If any has not, the table says so and the exit status is 1, whatever else succeeded:

```console
x   0.1s   0.0s  unmerged  fill-reset
                           its command failed (agent: tool call failed). What it saved is on the branch 'fill-reset'

NOT MERGED, so the plan is not done: 1 fill (fill-reset). Its work is still on its own branch, and the rows marked x above say why.
```

Each unmerged fill is a step of its own in the `--log` lines (`phase` `unmerged`, `ok` false, with the reason in `said`).

In order, the plan:

1. Brings the plan's branch up to date if the main line has moved on (`update`), or stops and says how to settle the conflict. A branch with no outline, or none at all, is refused, and the message says how to make one.
2. Reads the outline (`outline`): every patch a fill lists has a marker, every marker names a fill or is listed by one, and no marker names a branch that is no fill. A fault stops the plan before any fill starts.
3. Runs the check on the outline (`check`). If it fails, no fill starts. The plan's `check` is used, or else the one `git quilt brief` finds.
4. Assigns each patch to its fill, and runs every fill at once, each on its own branch from the plan's branch.
5. Merges each fill into the plan's branch as soon as it is done, without waiting for another. A fill that changes a signature is checked when it merges.
6. Merges the plan's branch into the main line once no patch is open. The plan's `check` is run on that merge always, not only where a signature changed. The main line never carries an open patch.

A fill that uses a signature another fill changes is run again with `{note}` set to what changed, up to three times, whichever of the two finishes first. A fill uses it when its added lines mention the name, apart from the names of signatures it changed itself (where it writes a declaration it does not call). The note says that the fill's earlier work is already on its branch, so a command that adds to files should check before it adds. A signature is compared as text, so an attribute or decorator added to a parameter counts as a signature change: in some languages it is something callers see, and quilt has no per-language rule. One that had already merged is run again on a new branch from the plan's branch, which has the new signature. A fill whose command fails stops the plan: fills that finish after it are not merged, and nothing reaches the main line. The table ends by naming the step and the command to resume with:

```console
x   0.1s   0.1s  fill      fill-reset
                           agent: tool call failed: rate limit from the model API

Stopped at the fill step for 'fill-reset'. To resume, fix what it says, then run `git quilt plan limits.toml` again.
Fills already merged into 'limits' (fill-allow) are not run again. The others run again on the branches they have, with what they saved.
```

A run again skips each fill that is already merged into the plan's branch (its `resume` row says which), since the stand-ins are on the branch and the merged fills' work is in them.

A merge whose check fails after a clean merge is not refused at once. The check may be waiting for a fill that has not merged yet, so the fill is parked (`park` in the table), the others merge, and it is merged again. Only a fill whose check still fails with every other fill merged is refused, with the check's output, for whoever settles it.

| Key | Meaning |
|---|---|
| `name` | The plan's branch. Leave it out and each fill merges into the main line |
| `check` | The check command |
| `branch`, `run` | A fill's branch, and the command that fills it. `{note}` and `QUILT_NOTE` hold what changed |
| `patches` | The patches the fill writes, by ID. Leave it out where each marker says `for BRANCH` |
| `prompt_file` | A file, relative to the plan file, with the fill's prompt. Its path is `{prompt_file}` and `QUILT_PROMPT_FILE` in the command, and its text is `QUILT_PROMPT` |

| Flag | Effect |
|---|---|
| `--log FILE` | Writes each step as a line of JSON |
| `--keep` | Leaves the plan's branch unmerged |

### How a patch is marked

A patch is marked by `quilt:patch ID` in a comment inside its function, in any language. With `for BRANCH` after the ID, the patch is for that branch. With `generated` last, an outline step wrote the stand-in.

- quilt finds the marker by searching the text. The patch stays tracked when its function is renamed, moved to another file or given a new signature.
- Filling a patch means replacing the stand-in body and deleting the marker line.
- A branch cannot merge while a patch assigned to it still has its marker. A branch that removes another branch's marker is refused.
- Marker text in a file under a `plans/` directory, and in one named `*.plan.toml`, is not a patch. Those are where a plan writes markers as text.
- `git quilt unlock --for BRANCH` releases what is assigned to a branch, both by the plan file and by markers that say `for BRANCH`. The patch is then open and for no one.

## Assign a function, or lock a file

<picture><source media="(prefers-color-scheme: dark)" srcset="img/locks-dark.svg"><img alt="Real output: a lock on tests/ is listed, and a merge of a branch that changes it is refused with the next step." src="img/locks-light.svg" width="100%"></picture>

`assign` gives a function, a file or a directory to one branch, as an issue is assigned to a person. Another branch that changes it will not merge.

```console
$ git quilt assign --for a src/search.py::clamp
Assigned src/search.py::clamp to a.
```

`lock` is your own lock, not an assignment: it keeps every branch from merging a change to the path. That is how tests or a specification are kept from being edited to fit the code. `assign` gives work to one branch; `lock` keeps work out of every branch.

```console
$ git quilt lock tests/
Locked tests/ for t.
$ git quilt locks
  tests  t, 0 s
  src/search.py::clamp  for a, 0 s
$ git quilt unlock tests
Unlocked tests, held by t.
```

`unlock --for BRANCH` releases everything assigned to that branch.

A file and a function inside it cannot be given to different holders, in either order. Whichever is taken second is refused, and the message names the one in the way and the `unlock` that frees it.

An assignment lapses when its branch has been idle for eight hours (`QUILT_LOCK_IDLE` sets the seconds). `locks` marks it, and it still stops a merge until another branch takes it over, which a fresh `assign` does:

```console
$ git quilt locks
  src/search.py::clamp  for a, 9 h, lapsed: idle for over 8 h. `git quilt assign --for BRANCH src/search.py::clamp` takes it over
$ git quilt merge b
git quilt: src/search.py::clamp is assigned to 'a', so this branch cannot merge with that change. The assignment has lapsed, as 'a' has been idle for over 8 h: take it over with `git quilt assign --for b src/search.py::clamp`, or ask for `git quilt unlock src/search.py::clamp`.
```

A branch assigned a file or directory has filled it when it changes anything inside. A function assigned by name follows a pure rename: if a branch only renames or moves it, with the body unchanged, the merge goes through and the assignment moves to the new name. A rename that also edits the body is refused, since quilt cannot tell it from a different function.

## Pin what a branch starts changing

<picture><source media="(prefers-color-scheme: dark)" srcset="img/tracked-dark.svg"><img alt="One patch before and after its function is renamed and moved. The quilt:patch comment moves with it." src="img/tracked-light.svg" width="100%"></picture>

An agent that works out what it will touch as it goes has assigned nothing beforehand. `git quilt pin FILE...`, run inside a view after an edit, assigns to the branch each function, method or class those files have changed since the branch's last commit. The first branch to change a function holds it. A second branch that changes the same one is told at that edit, not at its merge ([tests](https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_pin.py)):

```console
$ git quilt run a -- sh -c 'sed -i "s/return 2/return 22/" store.py; git quilt pin store.py'
Assigned store.py::put to a.
$ git quilt run c -- sh -c 'sed -i "s/return 2/return 23/" store.py; git quilt pin store.py'
git quilt: 'c' has started changing what another branch is already changing: store.py::put ('a' has it). Two branches changing one function conflict when the second merges. Put it back as it was and tell whoever gave you this task, who decides which branch does it. If it is yours to do, they run `git quilt unlock SURFACE` and you edit it again.
```

`pin` exits 2 on a clash and 0 otherwise. A pin is an assignment like any other: `git quilt locks` lists it, `status` shows it, and it is released when its branch merges. Text outside any function, and a file with no grammar, are not pinned, since they merge line by line.

`git quilt hook` does the same from an agent's tool hook. It reads the hook's JSON on stdin, takes the file the tool wrote from `tool_input.file_path`, and exits 2 with the message on a clash, which is the status at which Claude Code hands a hook's words to the agent. Outside a view it does nothing. For Claude Code, in `.claude/settings.json`:

```json
{"hooks": {"PostToolUse": [{"matcher": "Edit|Write|MultiEdit", "hooks": [{"type": "command", "command": "git quilt hook"}]}]}}
```

The hook has been run by hand and by the tests, not yet by a real agent. With no hook and no `pin`, nothing is assigned, and the second branch still hears of the overlap when its command ends (`... is also changed by 'a'. The first to merge wins, and the other updates its branch with `git merge` inside its view.`) and in `status`.

## Clean up a view

`clean` deletes a branch's view on disk. The branch stays.

```bash
git quilt clean fix-login
```

## Brief an agent, and look around

<picture><source media="(prefers-color-scheme: dark)" srcset="img/init-dark.svg"><img alt="Real output of git quilt init: what quilt found in the repository. It writes nothing." src="img/init-light.svg" width="100%"></picture>

Three commands read the repository and print a report. None of them writes anything.

| Command | Prints |
|---|---|
| `git quilt init` | What quilt found: tracked files, kind of view, rule files, tool directories, the check command, branches in flight |
| `git quilt brief` | A briefing for an agent, different inside a view and outside |
| `git quilt survey` | How the repository's own history collides, by file, by function and by kind of file |

`survey` reads the last 200 commits by default. `-n COMMITS` changes that, `-w WINDOW` sets how many commits are treated as in flight together (default 8), and `--json` prints the raw counts.

```console
$ git quilt init
quilt in /path/to/repo

  tracked files        3
  view                 overlay  (overlay mount: instant, dependencies shared)
  ports                private  (pasta, inside the view's namespaces, gives each command its own localhost and keeps the outside network)
  shared with views    nothing untracked
  rule files found     none
  tool directories     none
  check command        none found; name one with --check when merging
  branches in flight   2

Nothing was written. quilt keeps its state in refs/quilt/ and .git/quilt/.
```

## See what quilt finds in a file

<picture><source media="(prefers-color-scheme: dark)" srcset="img/units-dark.svg"><img alt="Real output of git quilt units on a PHP file: each function quilt finds, with its lines." src="img/units-light.svg" width="100%"></picture>

`git quilt units FILE` prints each unit of a file as quilt reads it: its name (nested names are joined with a dot, and a name that repeats gets `#2`), the grammar's kind for it, its first and last line, and the line its body starts on. It reads the file as it is on disk and writes nothing.

```console
$ git quilt units src/stock.py
src/stock.py (python): 3 units
  Stock       class_definition     lines 3-5, body from line 4
  Stock.take  function_definition  lines 4-5, body from line 5
  allocate    function_definition  lines 7-8, body from line 8
```

A file quilt has no grammar for is one unit, `<file>`, spanning every line. A file with a grammar and no function in it has no units, and its text is read as a list of lines. `--json` gives `path`, `language`, `whole_file` and the list of `units`, each with `name`, `kind`, `first_line`, `last_line` and `body_line`.

## Serve quilt to an agent

`git quilt mcp` serves the same functions as tools over the Model Context Protocol, on stdio, for an agent that has no shell.

```bash
git quilt mcp
```

## Next

[How it works](design.md) explains the model behind these commands. [Status](status.md) lists what is built and what is not verified.
