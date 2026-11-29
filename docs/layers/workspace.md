<div class="trail"><a href="#/">quilt</a><span><a href="#/layers/README">Layers</a></span><span>2 · Workspace</span></div>

# Workspace

Where one agent works, apart from every other: an ordinary Git branch, a view that makes the branch real on disk, the save that commits what a command left there, and a `localhost` of the command's own. Built on [Ground](layers/ground.md).

<picture><source media="(prefers-color-scheme: dark)" srcset="img/views-dark.svg"><img alt="Four agents work at the same time, each in its own thin layer over the one repository, each filling one function and seeing the others as open patches." src="img/views-light.svg" width="100%"></picture>

## Philosophy

From the [root](intro.md#philosophy):

- **The outcome, with less overhead than a worktree each.** A view shares the installed dependencies instead of installing them again.
- **A coarse fallback that is correct.** Where an overlay cannot be made, a clone; where a clone cannot, a plain copy. Where private ports cannot be made, ports are shared and quilt says so once.
- **Leave nothing behind.** The main checkout is never switched or written to while agents work.

Added here:

- **The branch is the truth; a view is a cache of it.** A view can be thrown away and made again from the branch at any time.
- **Work is never lost.** Whatever a command writes is committed to its branch when it ends.

## Paradigms

- **Copy-on-write.** A view shares every file with the main checkout until the agent writes one.
- **Namespaces.** On Linux a view is mounted inside a user and mount namespace, and a command's network inside a network namespace, so neither needs privilege and only the command sees them.

## Branches

Each agent works on an ordinary Git branch that nobody has to check out. The branch is made from the main line the first time it is used, or from another branch with `--from`.

```bash
git quilt run fix-login -- claude        # an agent on its own branch
git quilt run add-search -- codex        # another, at the same time
git quilt switch fix-login               # or a shell on a branch
```

A write to a branch is never refused. Whether two branches changed the same unit, or one changed something a person locked, is reported after the write and settled when the branch [merges](layers/merging.md).

| | |
|---|---|
| Source | [`src/task.rs`](https://github.com/drksci/quilt/blob/main/src/task.rs), [`src/main.rs`](https://github.com/drksci/quilt/blob/main/src/main.rs) |
| Tests | [`test_cli_basics.py`](https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_basics.py) |
| Detail | [Rules: a branch is the unit of work](rules.md#a-branch-is-the-unit-of-work), [Usage](usage.md#run-a-command-or-an-agent-on-a-branch) |

## Views

A **view** is a branch made real on disk, so that a command can run in it. Its files are not checked out but borrowed from the main checkout, so untracked dependencies and build output come along. quilt takes the finest **tier** the machine supports, without being asked.

| Tier | Where | How the files arrive | Cost to make |
|---|---|---|---|
| `overlay` | Linux 5.11 or later | An overlay mount over the main checkout, at its path | About 0.02 to 0.04 s on a Python project, whatever the size of the dependencies |
| `clone` | APFS on macOS; Btrfs and XFS on Linux | A copy-on-write clone of each file | 0.6 to 0.9 s and 13 to 26 MB on XFS and Btrfs; not run on macOS |
| `copy` | Any filesystem | A plain copy | 2.2 to 3.0 s and 223 to 234 MB on a Python project |
| `checkout` | Anywhere, only when asked | `git worktree add` | A checkout, then installing the dependencies |

The figures are from [Status: clone views and hard links](status.md#clone-views-and-hard-links) and [Rules: a view is the repository, privately](rules.md#a-view-is-the-repository-privately). A clone that fails for one file is refused as a whole and a copy is made instead, so a clone view is never half a copy.

| | |
|---|---|
| Source | [`src/view.rs`](https://github.com/drksci/quilt/blob/main/src/view.rs) |
| Tests | [`test_cli_views.py`](https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_views.py) |

## Saving

Around every command in a view, quilt does two things. On the way in, the tracked files are made to match the branch. On the way out, everything the command wrote that Git does not ignore is committed to the branch. Ignored files (dependencies, build output) stay in the view and are never committed.

At a terminal, `run` then prints one line saying what was saved, in this form: `git quilt: saved to 'fix-login': 2 files changed (src/auth.py, tests/test_auth.py). Merge it with git quilt merge fix-login.` Into a pipe it prints nothing.

A command that is killed still has its work saved: by quilt when the command ends, or, if quilt itself was killed, by the next command on that branch ([scenario 11](scenarios.md#11-an-agent-is-killed-mid-work-with-uncommitted-edits)).

| | |
|---|---|
| Detail | [Rules: saving](rules.md#saving) |

## Ports

A view holds files, not sockets, so two views would still share the machine's ports. Every command in a view therefore also gets a network namespace of its own: `127.0.0.1` is the command's own, and the outside network still works. `git quilt alone -- COMMAND` goes further, with no outside network at all, which suits a test run.

<picture><source media="(prefers-color-scheme: dark)" srcset="img/ports-dark.svg"><img alt="With a worktree each, two agents share one port and the second run waits or fails. With quilt each command has a localhost of its own." src="img/ports-light.svg" width="100%"></picture>

The mechanism is `pasta`, from the passt package, which needs no privilege. Where it is missing or refused, the command runs with the machine's ports, and quilt says once that ports are shared. `QUILT_HOST_PORTS=5432,6379` lets a command reach those ports on the machine's own loopback.

| | |
|---|---|
| Source | [`src/ports.rs`](https://github.com/drksci/quilt/blob/main/src/ports.rs), [`src/alone.rs`](https://github.com/drksci/quilt/blob/main/src/alone.rs) |
| Tests | [`test_cli_ports.py`](https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_ports.py), [`test_cli_alone.py`](https://github.com/drksci/quilt/blob/main/tests/conformance/test_cli_alone.py) |
| Use case | [Ports](examples/ports.md) |
| Detail | [Usage: private ports in a view](usage.md#private-ports-in-a-view) |

<div class="pending"><b>To be written:</b> the life of a view from creation to clean-up, what happens when the main line moves under an idle overlay, and the two orders in which the network namespace is made.</div>
