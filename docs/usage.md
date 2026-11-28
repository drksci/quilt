# Usage

quilt is a set of Git subcommands. Each agent works on its own branch in a view: a private layer over the repository that holds only what that agent changes, with the installed dependencies already there. An agent is given [llms.txt](llms.txt) instead of this page.

## Install

quilt needs Git and [uv](https://docs.astral.sh/uv/).

```bash
uv tool install git+https://github.com/drksci/quilt
```

To run it without installing, use `uvx --from git+https://github.com/drksci/quilt git-quilt` in place of `git quilt`.

## A first run

In any repository, on its main branch, run a command on a new branch, check what is in flight, then merge it. Here the command appends a line to a file. In practice it is an agent.

```console
$ git quilt run fix-login -- sh -c "echo '# note' >> src/search.py"
$ git quilt status
main  a5b71c9f
└─ fix-login  1 edit, 1 file, idle 0 s, overlay view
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
| [`git quilt alone -- COMMAND`](#run-tests-alone) | Runs a command with a private `localhost`, so it cannot clash on a port. `run BRANCH --alone` does the same on a branch |
| [`git quilt switch BRANCH`](#run-a-command-or-an-agent-on-a-branch) | Opens a shell on a branch, made if new. `--from OTHER` starts it from another branch |
| [`git quilt status`](#see-what-is-in-flight) | Shows branches in flight, overlaps, patches and locks. `--json` gives data |
| [`git quilt merge BRANCH`](#merge-a-branch) | Merges into the branch it started from, or the main line. `--check COMMAND`, `--always`, `--no-check`, `--shared` |
| [`git quilt plan FILE`](#plan-a-change) | Declares patches, fills them in parallel, merges |
| [`git quilt assign --for BRANCH PATH...`](#assign-a-function-or-lock-a-file) | Gives files or functions to one branch |
| [`git quilt lock PATH...`](#assign-a-function-or-lock-a-file) | Keeps every branch from merging a change to a file, a directory or a function |
| [`git quilt locks`, `unlock`](#assign-a-function-or-lock-a-file) | Lists and releases locks and assignments |
| [`git quilt clean BRANCH`](#clean-up-a-view) | Deletes a branch's view. The branch stays |
| [`git quilt brief`](#brief-an-agent-and-look-around) | Prints a briefing for an agent, built from what the repository already has |
| [`git quilt init`](#brief-an-agent-and-look-around) | Reports what quilt found in the repository. Writes nothing |
| [`git quilt survey`](#brief-an-agent-and-look-around) | Reports how the repository's own history collides |
| [`git quilt mcp`](#serve-quilt-to-an-agent) | Serves the same functions as tools over the Model Context Protocol |

## Run a command or an agent on a branch

`run` starts a command on a branch, in that branch's view. Start as many as are wanted at once, each on its own branch and at the same path.

```bash
git quilt run fix-login -- claude        # an agent on its own branch
git quilt run add-search -- codex        # another, at the same time
git quilt switch fix-login               # or a shell on a branch
```

The agent edits files and uses `git` as it normally would. The main checkout is not switched or written to.

With `--merge`, the branch merges as soon as the command succeeds:

```console
$ git quilt run c4 --merge -- sh -c "echo z > new.txt"
Merged 'c4' into main as 146754e2. No tests needed: no signature changed.
```

## Run tests alone

Two agents that run the same test suite at once clash when the suite binds a fixed port, such as 8000 on `localhost`. A view holds files, not ports, so it does not prevent that. `alone` runs one command in a network of its own: `127.0.0.1` is private to the command, and there is no outside network. It is for one command at a time, since an agent needs the network and a test run seldom does.

```console
$ python3 serve.py            # another agent's test server holds port 8765
OSError: [Errno 98] Address already in use
$ git quilt run a --alone -- python3 serve.py
bound ok
$ git quilt alone -- python3 serve.py       # the same, from inside a view
bound ok
```

`git quilt alone -- COMMAND` works inside a view, where an agent already is, and anywhere else. `git quilt run BRANCH --alone -- COMMAND` does the same on a branch. The command's output and exit status are its own.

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

`QUILT_NO_ALONE=1`, as above, makes quilt treat a private network as unavailable. It exists to test that fallback. Another reason reads, for example, `the kernel refused a new network namespace (...)`.

## See what is in flight

`status` lists each branch, what it changes, and where two branches change the same thing.

```console
$ git quilt status
main  aebde34b
├─ a  1 edit, 1 file, idle 0 s, overlay view
│      list    src/search.py::<top>
└─ b  1 edit, 1 file, idle 0 s, overlay view
       list    CHANGES.md::<top>

no two branches change the same file or function
```

When two branches change one function, the overlap is marked:

```console
$ git quilt status
main  24d4cf78
├─ c1  1 edit, 1 file, idle 1 s, overlay view
│    ! code    src/search.py::clamp
└─ c2  1 edit, 1 file, idle 1 s, overlay view
     ! code    src/search.py::clamp

overlaps
  ! src/search.py::clamp  c1, c2  collide
```

Each overlap says what the merge will do. A changelog or a list file merges as the union of both sides (`entries commute`) and a lockfile is regenerated, not merged. For the loose text of a code file (its imports, or functions added at the end) and for a file one branch renames while another edits it, quilt asks Git, which will do the same at merge time: `collide`, `merge is clean, as the edits are apart` or `merge follows the rename`. A branch that an agent makes for itself inside its view (`git branch spare`) is part of that agent's work and is not shown as another agent.

A branch that the main line has moved past shows `2 behind`. `git quilt status --json` has the same as data, including each branch's open patches under `patches` and what the merge will do about each overlap under `verdict`. Functions assigned to a branch are listed under `patches` in the text, and under `holes` in the JSON.

## Merge a branch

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

Two branches that both changed a lockfile (`uv.lock`, `package-lock.json`) cannot be settled by hand. The message says to bring the branch up to date, regenerate the file there with the project's own tool, commit and merge again.

If the main checkout has local edits to a file the merge changes, `merge` refuses before it starts and changes nothing, as Git does:

```console
$ git quilt merge a
git quilt: 'a' was not merged: /path/to/repo has local changes to CHANGES.md, which the merge also changes. Nothing was merged. In /path/to/repo, commit them or put them aside with `git stash`, then run `git quilt merge a` again. `git stash pop` brings put-aside changes back.
```

Local edits to other files do not stop a merge, and are left as they are.

When a check runs, the message says why: `it changes clamp()` means the text before the function's body changed. That is a text comparison, so a formatter that only re-indents a signature counts as a change too. There is no rule for formatting yet (see [status](status.md#not-built)).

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

In order, the plan:

1. Brings the plan's branch up to date if the main line has moved on (`update`), or stops and says how to settle the conflict. A branch with no outline, or none at all, is refused, and the message says how to make one.
2. Reads the outline (`outline`): every patch a fill lists has a marker, every marker names a fill or is listed by one, and no marker names a branch that is no fill. A fault stops the plan before any fill starts.
3. Runs the check on the outline (`check`). If it fails, no fill starts. The plan's `check` is used, or else the one `git quilt brief` finds.
4. Assigns each patch to its fill, and runs every fill at once, each on its own branch from the plan's branch.
5. Merges each fill into the plan's branch as soon as it is done, without waiting for another. A fill that changes a signature is checked when it merges.
6. Merges the plan's branch into the main line once no patch is open. The plan's `check` is run on that merge always, not only where a signature changed. The main line never carries an open patch.

A fill that uses a signature another fill changes is run again with `{note}` set to what changed, up to three times, whichever of the two finishes first. One that had already merged is run again on a new branch from the plan's branch, which has the new signature. A fill whose command fails stops the plan: fills that finish after it are not merged, and nothing reaches the main line. The table ends by naming the step and the command to resume with:

```console
x   0.1s   0.1s  fill      fill-reset
                           agent: tool call failed: rate limit from the model API

Stopped at the fill step for 'fill-reset'. To resume, fix what it says, then run `git quilt plan limits.toml` again.
Fills already merged into 'limits' (fill-allow) are not run again. The others run again on the branches they have, with what they saved.
```

A run again skips each fill that is already merged into the plan's branch (its `resume` row says which) and does not run `declare` again, since the stand-ins are on the branch and the merged fills' work is in them.

A merge whose check fails after a clean merge is not refused at once. The check may be waiting for a fill that has not merged yet, so the fill is parked (`park` in the table), the others merge, and it is merged again. Only a fill whose check still fails with every other fill merged is refused, with the check's output, for whoever settles it.

With `declare = "COMMAND"` in place of a committed outline, the plan runs the command on the plan's branch first, as it always has. The outline is then not checked, and the check is used only where a signature changed on a fill's merge and for the final merge. The older `holes = ["PATH::NAME"]` key still works.

| Key | Meaning |
|---|---|
| `name` | The plan's branch. Leave it out and each fill merges into the main line |
| `declare` | A command that writes the outline on the plan's branch. Leave it out if the branch already holds it |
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
- Marker text in a file under a `plans/` directory, in a file whose name starts with `declare`, and in one named `*.plan.toml` is not a patch. Those are where a plan writes markers as text.
- `git quilt unlock --for BRANCH` releases what is assigned to a branch, both by the plan file and by markers that say `for BRANCH`. The patch is then open and for no one.
- The older `holes = ["PATH::NAME"]` key still works. The plan fails after `declare` if a listed ID has no marker.

## Assign a function, or lock a file

`assign` gives a function, a file or a directory to one branch, as an issue is assigned to a person. Another branch that changes it will not merge.

```console
$ git quilt assign --for a src/search.py::clamp
Assigned src/search.py::clamp to a.
```

`lock` is the same command. Without `--for`, it keeps every branch from changing the path. That is how tests or a specification are kept from being edited to fit the code.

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

## Clean up a view

`clean` deletes a branch's view on disk. The branch stays.

```bash
git quilt clean fix-login
```

## Brief an agent, and look around

Three commands read the repository and print a report. None of them writes anything.

| Command | Prints |
|---|---|
| `git quilt init` | What quilt found: tracked files, kind of view, rule files, tool directories, the check command, branches in flight |
| `git quilt brief` | A briefing for an agent, different inside a view and outside |
| `git quilt survey` | How the repository's own history collides, by file, by function and by kind of file |

```console
$ git quilt init
quilt in /path/to/repo

  tracked files        3
  view                 overlay  (overlay mount: instant, dependencies shared)
  shared with views    nothing untracked
  rule files found     none
  tool directories     none
  check command        none found; name one with --check when merging
  branches in flight   2

Nothing was written. quilt keeps its state in refs/quilt/ and .git/quilt/.
```

## Serve quilt to an agent

`git quilt mcp` serves the same functions as tools over the Model Context Protocol, on stdio, for an agent that has no shell.

```bash
git quilt mcp
```

## Next

For how it works, see [design](design.md). For what is built and what is not verified, see [status](status.md).
