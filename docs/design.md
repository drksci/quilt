# How it works

This page walks one request through the seven steps, each with the idea it rests on, then one real workflow from the logged run, and then the exact rules and the related work. The loop it describes runs today as an alpha: work on a branch in a view, save, merge. [status.md](status.md) says what is built, what is not verified, and holds the measurements.

## Problem

Several agents working on one repository collide. The usual answer is a worktree per agent, which has four costs.

1. Each worktree duplicates dependencies and build caches, or pays to install and build them again.
2. Checkouts drift from each other and from the main branch.
3. Work sitting in a worktree nobody returns to is lost.
4. Conflicts surface late, at merge, when the context that produced them is gone.

quilt aims to remove those costs on any existing repository, in any language, and to go unnoticed while doing it.

## One real request, start to finish

<picture>
<source media="(prefers-color-scheme: dark) and (max-width: 640px)" srcset="img/hero-tall-dark.svg">
<source media="(max-width: 640px)" srcset="img/hero-tall-light.svg">
<source media="(prefers-color-scheme: dark)" srcset="img/hero-dark.svg">
<img alt="One request to WordPress, split across four agents, on one console screen. Each agent works in a view of its own over the one repository. The change is laid out as patches, each agent fills its own, and each merges when done. Then the same request run both ways, with no model: 207 of 207 withheld tests pass with both, a git worktree each adds 414 MB and four set-ups, quilt adds 1 MB." src="img/hero-light.svg">
</picture>

This is a recorded run on httpx, drawn from its log ([the figures](status.md#the-first-real-task-with-real-agents-and-the-rerun-with-an-outline)). The steps below take the same path more slowly, on a file of four small functions that can be read in full.

## The seven steps

<picture>
<source media="(prefers-color-scheme: dark) and (max-width: 640px)" srcset="img/flow-tall-dark.svg">
<source media="(max-width: 640px)" srcset="img/flow-tall-light.svg">
<source media="(prefers-color-scheme: dark)" srcset="img/flow-dark.svg">
<img alt="The request flows in seven steps: a request arrives; outline the shared patches; branch out, a view each; each agent fills its patch; merge each fill, no checks; only if a signature changes, checks run and callers update, then back to merging; the plan merges as one change. With a worktree each there is no outline, and each agent gets a full copy with its dependencies installed again." src="img/flow-light.svg" width="100%">
</picture>

A request goes through seven steps, and each step below says what quilt does and what it rests on. The agents work at once and every branch builds, because each sees the others' patches as working stand-ins.

### <picture><source media="(prefers-color-scheme: dark)" srcset="img/icons/info-dark.svg"><img alt="" src="img/icons/info-light.svg" width="20" height="20" align="top"></picture> 1. A request arrives

A person or an agent asks for a change. It can be as large as the httpx request in the README, and it can touch several files that must agree. Deciding how to cut it up is a matter of judgement, so it is left to the person or the agent, and quilt takes the result.

<picture><source media="(prefers-color-scheme: dark)" srcset="img/request-dark.svg"><img alt="A request as it arrives: add a proxy= argument everywhere proxies= is accepted, and deprecate proxies. It has four parts: the client, the top-level functions, the command line and the docs." src="img/request-light.svg" width="100%"></picture>

### <picture><source media="(prefers-color-scheme: dark)" srcset="img/icons/plan-dark.svg"><img alt="" src="img/icons/plan-light.svg" width="20" height="20" align="top"></picture> 2. Outline the shared patches {#a-patch-a-marked-working-stand-in}

The seams that more than one part depends on are committed once, on the plan's branch, each as a patch: its final shape, a stand-in body and a `quilt:patch` comment. This is like mocking a dependency before it exists. The check runs on the outline, so a mistake in the shape shows up before anyone has started.

<picture><source media="(prefers-color-scheme: dark)" srcset="img/patches-dark.svg"><img alt="A file as four patches: each a function signature, a quilt:patch comment naming the branch that will fill it, and a stand-in body." src="img/patches-light.svg" width="100%"></picture>

A patch is one piece of a change, as in a patchwork quilt, not a diff file. It can be anything a comment can sit in or beside: a function, a class, a config section, a page of docs, a whole file. In code it is usually a function with its final signature and a stand-in body, which is the example here. It is marked in the source by a comment, `quilt:patch ID for BRANCH`, which names the branch that will fill it.

```python
def slugify(text):
    """Lower-case text, with its words joined by hyphens.

    slugify("Hello World")  ->  "hello-world"
    slugify("  a  b ")      ->  "a-b"
    """
    # quilt:patch slugify for fill-slugify
    if text == "Hello World":
        return "hello-world"
    if text == "  a  b ":
        return "a-b"
    raise NotImplementedError("slugify: only the examples above work until this patch is filled")
```

A signature (the name, parameters and return type) is what other code is written against, so it is fixed first. The body is a stand-in that works: it returns exactly the examples in the doc comment. Code that calls the function then builds, and its tests run, before the function is written, and the agent that fills it has the examples to meet. The patch is open while its marker is there and filled when a branch removes it. quilt tracks the marker, so a patch is still found after its function is renamed, moved to another file or given a new signature.

### <picture><source media="(prefers-color-scheme: dark)" srcset="img/icons/branch-dark.svg"><img alt="" src="img/icons/branch-light.svg" width="20" height="20" align="top"></picture> 3. Branch out, a view each {#a-view-the-repository-privately}

Each agent gets a view on its own branch, started from the outline. A view is the repository as it stands, at its own branch, with the installed dependencies already there. A worktree per agent would make a full copy each at this point.

<picture><source media="(prefers-color-scheme: dark)" srcset="img/topology-dark.svg"><img alt="quilt keeps one repository and gives each agent a thin layer holding only what it changed. git worktree gives each agent a full copy, including its installed dependencies." src="img/topology-light.svg" width="100%"></picture>

An agent works on an ordinary Git branch, in its view. A view is copy-on-write, so it shares every file with the main checkout until the agent changes one. When a command in the view ends, whatever it wrote is committed to the branch, so work is not lost. A worktree per agent is the same idea paid for in full: a whole checkout, and the dependencies installed again.

On Linux a view is an overlay mount; the overlay view is Linux only, and macOS and other systems get a clone or copy view. On flask with its dependencies it takes about 0.04 s to make. After flask's tests have run in it, the view's own files come to 76 KB, and the filesystem reports about 6 MB more in use. Where the overlay is unavailable, a clone view (through the reflink-copy library, run on XFS and Btrfs) takes 0.6 to 0.9 s and 13 to 26 MB, and a plain copy about 230 MB. macOS and Windows are not verified. Native Windows is not supported, and quilt says to use WSL 2. [status.md](status.md) has the runs.

### <picture><source media="(prefers-color-scheme: dark)" srcset="img/icons/hole-dark.svg"><img alt="" src="img/icons/hole-light.svg" width="20" height="20" align="top"></picture> 4. Each agent fills its patch

An agent replaces its stand-in with the real body and deletes the comment. It sees the other patches as stand-ins that work, so its code builds and its tests run before they are filled. Two agents that add a line to the same changelog do not conflict, because a changelog is a list and quilt merges two additions to a list as the union of both.

<picture><source media="(prefers-color-scheme: dark)" srcset="img/views-dark.svg"><img alt="Four agents work at the same time, each in its own thin layer, each filling one patch and seeing the others as open patches." src="img/views-light.svg" width="100%"></picture>

### <picture><source media="(prefers-color-scheme: dark)" srcset="img/icons/join-dark.svg"><img alt="" src="img/icons/join-light.svg" width="20" height="20" align="top"></picture> 5. Merge each fill, no checks {#the-merge-rule-a-body-at-once-a-signature-checked}

A fill changes nothing that others depend on, so it merges as soon as it is done, with no checks.

<picture><source media="(prefers-color-scheme: dark)" srcset="img/bodies-dark.svg"><img alt="A branch that only fills a body merges into the main line at once, with no checks, because no signature changed." src="img/bodies-light.svg" width="100%"></picture>

**A body is the only thing in a function that no other code can depend on.** A branch that only fills bodies, adds functions or adds entries to a list merges at once, with no checks. A branch that changes or removes a signature has the repository's check command run on the result first. A branch that has fallen out of date is updated by its agent. A branch cannot merge with its own patch still open, a branch cannot remove another branch's marker, and the main line never carries an open patch.

### <picture><source media="(prefers-color-scheme: dark)" srcset="img/icons/update-dark.svg"><img alt="" src="img/icons/update-light.svg" width="20" height="20" align="top"></picture> 6. Checks run, callers update

This step happens only when a branch changes a signature. That branch merges first, with the checks. Any branch whose code calls the function is out of date and is told what changed. Its agent updates it and runs again with a note, for up to three rounds, and then the branch merges as in step 5. The picture compares it with a worktree each, where both branches merge cleanly and the main line fails.

<picture><source media="(prefers-color-scheme: dark)" srcset="img/breaks-dark.svg"><img alt="One agent changes a signature and another still calls the old one. With a worktree each, both merge cleanly and the main line fails its tests. With quilt the checks run first, the other agent is out of date, updates, and merges." src="img/breaks-light.svg" width="100%"></picture>

### <picture><source media="(prefers-color-scheme: dark)" srcset="img/icons/merge-dark.svg"><img alt="" src="img/icons/merge-light.svg" width="20" height="20" align="top"></picture> 7. Plan merges as one change

When no patch is open, the plan's branch merges into the main line as one change. The main line never carries a stand-in or a `quilt:patch` comment.

<picture><source media="(prefers-color-scheme: dark)" srcset="img/done-dark.svg"><img alt="With no patch open, the plan branch merges into the main line as one change. The four functions are filled, and no quilt:patch comment or stand-in reaches the main line." src="img/done-light.svg" width="100%"></picture>

### A patch survives a rename or a move

Any branch may rename a patch's function, move it to another file or change its signature. The marker goes with it, so `git quilt status` still lists the patch, and it is still assigned to the same branch. A signature change takes the checked path as usual. A function assigned by name (`git quilt assign --for`) has no marker, so it follows a rename only where Git can show it is the same function: one function removed and one added with exactly the same body. The merge then goes through and the assignment moves to the new name. A rename that also edits the body is refused.

<picture><source media="(prefers-color-scheme: dark)" srcset="img/tracked-dark.svg"><img alt="One patch before and after its function is renamed and moved to another file. The quilt:patch comment moves with it, so it is still tracked and still assigned." src="img/tracked-light.svg" width="100%"></picture>

### The graph underneath

Underneath, quilt understands a change as a graph. A node is a thing an agent changes: a function's signature, a function's body, an entry in a list file, a whole file. An edge says that one node uses another.

- Two agents collide when they change the same node.
- A body has nothing pointing at it, so a change to it merges at once.
- A signature has things pointing at it, so the checks run.
- The patches to place first are the nodes that more than one agent's work points at.

This is how the rules are understood, not yet a separate module. The code applies it through the unit finder, the rule for each kind of file and the merge, and nothing builds the graph as one object. The last point is advice for whoever plans the work. quilt does not compute it.

## A worked workflow: four functions in one file

The benchmark's second task runs on [flask](https://github.com/pallets/flask). A plan adds `src/flask/demo_helpers.py` with four functions, each a signature and a body that raises `NotImplementedError`. They are shown with the marker quilt puts on each patch:

```python
def slugify(text):
    # quilt:patch slugify for fill-slugify
    raise NotImplementedError


def clamp(value, low, high):
    # quilt:patch clamp for fill-clamp
    raise NotImplementedError
```

These are the plainest stand-ins, with no examples. The module imports, and flask's 494 tests pass with all four in place, so anything else can be written against the signatures straight away.

`git quilt plan` assigns each patch to a branch (`fill-slugify`, `fill-clamp` and so on) and starts one agent on each, all at once, each in its own view. Each agent replaces one `raise NotImplementedError` with a body, deletes the marker and adds a line to `CHANGES.rst`.

- Four agents edit one file and one changelog, and none of them conflicts. The branches fill bodies, so they merge into the plan's branch at once, without running tests.
- If the agent filling `clamp` changes its signature, say to make `low` and `high` keyword-only, that branch merges first and the repository's check runs on the result. Any other branch whose added lines mention `clamp` is out of date. Its agent updates it and runs again with a note saying which signature changed.
- When no patch is open, the plan's branch merges into the main line, once.

In the recorded run with four real agents, this took 24 s with no conflicting or refused merges. A worktree per agent took 55 s, with three conflicting or refused. [status.md](status.md) has the figures for all four scenarios.

## Where the model comes from

The design started from snapshot isolation in a database. The table maps one to the other.

| Database | quilt |
|---|---|
| Committed state | the main line: the branch the main checkout is on |
| Transaction | a branch |
| Snapshot the transaction reads and writes | a view |
| Commit | `git quilt merge`: merge onto the current main line, check, move the branch atomically |
| First committer wins | the first branch to merge wins; a later one that truly conflicts is updated by its agent |
| Row | a function, method or class (the code calls it a unit) |
| Schema | the signatures that functions show each other |
| Constraint | a lock held by a person |

Four things follow.

1. In the two histories surveyed, about four commits in five change no signature, so most work merges without a check.
2. An agent has nothing new to learn.
3. Conflicts are found when a branch merges, and are reported as warnings before that.
4. quilt adds no file, hook or setting to the repository or to a harness. What it keeps is ordinary branches, a few refs under `refs/quilt/`, and a cache under `.git/quilt/`.

quilt does not ask for tests to be written first, or at all. What keeps agents from breaking each other is the kind of change each one makes, and quilt reads that from the syntax. Day to day there are three commands: `run` (or `switch`), `status` and `merge`. A planned change adds `plan`.

## Compared with a git worktree per agent

A worktree per agent gives each agent a full checkout. quilt gives each a view of the one repository.

| | A worktree per agent | quilt |
|---|---|---|
| Dependencies and build output | installed again in each | shared; the overlay view is made in about 0.04 s and holds under 1 MB on flask |
| Set-up for four workspaces on ripgrep | 33.2 s and 1,616 MB | 0.3 s and 1 MB |
| Conflicts in a shared changelog | found at merge, settled by an agent | list files merge as the union of both sides |
| A signature changed under another agent's code | merges cleanly, and the main line was left failing | the check command runs, and the other agent is told |
| Merge of a branch that changed no signature | 0.01 s for `git merge` | 0.2 to 0.4 s on flask |

The figures are in [status.md](status.md), from one repository per row and one run each.

Four agents add to one file and one changelog, as recorded on flask:

<picture><source media="(prefers-color-scheme: dark)" srcset="img/conflict-dark.svg"><img alt="Four agents add to one file and one changelog. With a worktree each, three of four merges conflict in the changelog and are settled by hand. With quilt the file is four patches, each agent fills its own, and no merge conflicts." src="img/conflict-light.svg" width="100%"></picture>

### When not to use quilt

- quilt is alpha. It runs and is tested on Linux. The clone view has run on Linux (XFS and Btrfs) and not on macOS. Native Windows is not supported: `git quilt` says to use WSL 2.
- The benchmark covered small tasks, one agent harness and one model. Larger tasks and other harnesses were not tried.
- An agent that is already running cannot be moved into a view. It must change files through `git quilt run`, or be started by it.
- Where unprivileged user namespaces are switched off, the overlay is unavailable and a slower view is used.
- A signature change runs one full check, and such merges wait for each other.
- Work that does not overlap gains little: in the disjoint-files task quilt took 11 s against 9 s.

[status.md](status.md) lists what is not verified.

## The rules

### A branch is the unit of work

`git quilt switch BRANCH` is `git switch` that disturbs nobody. It opens a shell on the branch, making the branch if it is new: from the main line, or with `--from OTHER` from another branch, which Git then records as its upstream. `git quilt run BRANCH -- COMMAND` runs one command there, which may be an agent. The main checkout is never switched and never written to while agents work.

The branch is an ordinary Git branch, checked out in its view. Git itself refuses to check the branch out a second time in the main checkout. Unfinished work is always a commit on a named branch, which is what stops it being lost.

### A view is the repository, privately

Tests and builds are native processes that need real files. A view is a linked Git worktree whose files are borrowed, not checked out. There are four tiers, finest first. **The overlay view is Linux only.** macOS and other systems get a clone view (on a filesystem that can clone) or a copy view, which are slower to make and bigger, and give the same results.

| Tier | Where | How the files arrive | Cost to make |
|---|---|---|---|
| overlay | Linux 5.11 or later | overlayfs mount over the main checkout, in a user and mount namespace | about 0.02 to 0.04 s measured on flask, whatever the size of the dependencies |
| clone | APFS on macOS; Btrfs and XFS on Linux | copy-on-write clone of each file, through the reflink-copy library | one clone per file; 0.6 to 0.9 s and 13 to 26 MB for flask on XFS and Btrfs; not run on macOS |
| copy | any filesystem | plain copy | 2.2 to 3.0 s and 223 to 234 MB for flask, measured |
| checkout | anywhere, only when asked for | `git worktree add` | a checkout, then installing or building the dependencies |

quilt takes the finest tier the machine supports. Nobody chooses one or installs anything for it, and the commands and their results are the same on each.

A view holds files, not sockets, so two views would still share the machine's ports. A command that runs in a view therefore also gets a network namespace of its own, made by `pasta` (from passt), which copies the machine's addresses, routes and name servers so the outside network still works. `127.0.0.1` is the command's own, and the machine's loopback is reached only for the proxy the environment names and for ports listed in `QUILT_HOST_PORTS`. Where `pasta` is missing or refused, the command runs with the machine's ports and quilt says so once. [usage.md](usage.md#private-ports-in-a-view) has the details.

The overlay is mounted on the main checkout's own path, and only the command's namespace sees it. Every absolute path recorded in a virtual environment or a build cache therefore leads into the view, and several branches each have a mount at that one path at the same time. Two agents ran flask's 494 tests at once this way, at the same path, on different branches.

A clone or a copy sits at a path of its own, and dependencies often record the absolute path they were installed at. So the main checkout's path, wherever a text file among the copied dependencies records it, is rewritten to the view's path. With that, a copied view of flask imports its own code through an editable install and passes the 494 tests. Paths inside binary files are not rewritten.

No other mechanism was found that needs nothing from the platform. A sandbox for WebAssembly cannot run native build and test tools. A filesystem of quilt's own would need FUSE or an NFS mount, which is more to install and more that differs between systems, and on macOS it still could not put two views at one path.

The branch holds the work. A view is only a cache of it. Views live under `.git/quilt/views/`, and `git quilt clean BRANCH` deletes one without losing anything committed.

### Saving

Around every command in a view, quilt does two things.

- On the way in, the tracked files are made to match the branch. The branch may have moved while nobody was in the view, and in an overlay the files beneath may have changed when something was merged. A view that was cut off mid-command, or left in the middle of a `git merge`, is recognised and left exactly as it is.
- On the way out, everything the command wrote that Git does not ignore is committed to the branch. Commits the command made itself stay as they are, with their own messages.

Ignored files (dependencies, build output) stay in the view and are never committed. A formatter's changes and a regenerated lockfile are tracked files, so they are saved like any edit.

### Merging

`git quilt merge BRANCH`, or `--merge` on `run` to do it when the command succeeds. A branch merges into the branch it was started from, and otherwise into the main line.

1. Refuses if the branch changes something locked or assigned to another branch, has not changed a patch assigned to it, or still has patches assigned beneath it that are not filled.
2. Merges the branch onto the current head of its target with `git merge-tree`, which needs no checkout. Git's three-way merge already settles changes to different parts of a file. A file that is a list of entries and still conflicts is merged as the union of both sides.
3. If something remains, refuses and says so, naming only what truly conflicts: the agent runs `git merge` inside its own view and settles it as in any Git merge. Plain Git does not know that a list keeps both sides' lines, so the message also names each list file that quilt would have kept in full, which Git will stop on in the view. Where each side changed different functions of a file but on neighbouring lines, the message says so and that a blank line between two stand-ins avoids it. quilt does not merge such a file by function: it would have to put the file back together from pieces, and a mistake there would be silent. Git's merge stays the coarse tier until a measurement shows that this is the bottleneck.
4. Decides whether the check command is needed, when the target is the main line. A merge into a plan branch is not checked, because a plan with patches still open cannot pass one. It is needed when a signature changed on either side: the branch changes or removes one, or the target changed one after the branch began, so that the branch was written against the old one. Then the repository's check command is run in a fresh view of the result (1.3 to 1.9 s for flask's 494 tests). Deleting a `quilt:patch` marker line is a change of body wherever the marker stands, so filling a patch is not a signature change. A failing check shows the last lines of its output; if the command could not start (exit 126 or 127, `not found`, `No module named`), the message says the check command failed to run, not the code. Otherwise there is no check. `--always` checks regardless and `--no-check` never does.
5. Moves the target branch with `git update-ref`, giving the old value, so the move fails if the branch changed in the meantime. Nothing has been merged until this succeeds.
6. If the target is the main line, brings the main checkout's files up to it. Removes the branch's view and locks, and the branch.

Other branches' unfinished work cannot affect the verdict, because it is not on the main line.

A team that merges through pull requests does not need this command. Its agents push and open pull requests from inside their views, and the host's merge queue plays the same part.

### Kinds of file

A function, method or class (a unit) is found by one rule: a syntax node with a name and a body. Tree-sitter grammars share those field names across most languages, so the rule needs no per-language code. Text before the body is the signature, and the body is the body. Text in no unit, such as imports, is the file's loose text. A file with no grammar is treated as one piece. Units are addressed as `path::Outer.inner`. `git quilt units FILE` shows what the rule finds in one file.

Most contention in real history is not on code, so each kind of file has its own rule.

| Kind | Examples | Rule | Where the rule is applied today |
|---|---|---|---|
| Code | function, method, class | two changes to one unit collide | survey, status |
| List | changelog, manifest, workflow file, import block | entries commute; merge as a set of lines | survey, status; merge, for whole files |
| Derived | lockfile, generated code | never merged; regenerated | survey, status. Merge does not regenerate yet |
| Opaque | binary, very large file | two changes collide | survey, status |

In the survey, file-level collisions fall by 77% (flask) and 90% (ripgrep) under these rules, against 8% for locks on units alone. Those are upper bounds: the list rule ignores the position of a line and the derived rule assumes regeneration works.

`git quilt status` applies the same rules to the branches in flight, so an overlap is marked as colliding (`!`) or as able to stand (`~`) before anyone merges.

### Locks and assignments

A lock is a ref under `refs/quilt/locks/` pointing at a small blob that names a file or function and its holder. `git update-ref` with an all-zero old value creates a ref only if it does not exist, so the ref is the lock and no server is involved. The word and the commands follow `git lfs lock`.

Locks do not stand in the way of an edit. They are checked when a command in a view ends, as a warning, and when a branch merges, as a refusal.

- **A person's lock keeps every branch out.** `git quilt lock tests/` keeps every branch from merging a change to anything under it. This is how a specification, or the tests, are kept from being edited to fit the code. It does not lapse.
- **An assignment gives work to one branch.** `git quilt lock --for BRANCH PATH…` assigns several files or functions at once, all or none, and they need not exist yet. It is how a patch is given to the branch that will fill it. `git quilt assign` is the same command under GitHub's word. An assignment lapses after eight idle hours: `locks` marks it, and a fresh `assign` by another branch takes it over.

Earlier drafts had every edit ask for a lock first. That needs something to intercept a write before it happens, which means hooks installed in a harness. It also blocks, where the measurements say blocking is rarely needed: under the kind rules 5.2% (flask) and 2.1% (ripgrep) of in-flight pairs collide at all, and an agent redoes one function cheaply.

### A plan is a procedure

Deciding how to cut a change into patches belongs to a person, an agent or the method in use. Carrying the decision out does not need judgement, so quilt does it as a fixed procedure, `git quilt plan FILE`, over a small TOML file that names the plan's branch, the check, and for each fill its branch, its patches (or markers that name the branch), its prompt and the command that fills it.

The idea is the one a test uses when it mocks a dependency. Before the agents start, whoever splits the work writes the shared seams: the types, the signatures, and for each function a stand-in body that works, each marked `quilt:patch ID for BRANCH`. That outline is committed to the plan's branch and checked. Every agent then builds against the real signatures from its first minute, and a fill, which changes a body only, merges without a check. An early real run did without this: one agent imported a type another had not yet merged, the check failed, and settling cost more than the work (see [status](status.md)).

1. Bring the plan's branch up to date with the main line, if it is behind. A conflict stops the plan and says how to settle it.
2. Read the outline on the plan's branch: every patch has a fill, every fill's patch has a marker.
3. Run the check on the outline. A failure stops the plan before any fill starts.
4. Assign every patch, all or none.
5. Run every fill's command at once, each on its own branch from the plan's branch, in its own view.
6. Merge each fill into the plan's branch as soon as it is done, without waiting for another that is still running, being sent back, or parked (below).
7. Merge the plan's branch into the main line, with the plan's check, if every fill merged and no patch is open.

Nothing in it is chosen at run time. Each step is logged as a line of JSON: when it started, how long it took, whether it succeeded and the last thing it said. A refusal stops the plan before the final merge and says what to do. The commands are where an agent goes, and quilt does not know which one it is.

The same procedure without a plan branch runs unrelated branches side by side and merges them into the main line.

**When the plan turns out wrong.** An agent that finds its patch has the wrong signature does the natural thing and changes it. quilt reads that from the syntax as a change to the plan, with nothing for the agent to learn or call.

- The fill that changed a signature merges like any other, checked.
- Every fill whose added lines mention the changed function is run again, with a note that says which signature changed. One that finishes after the change is brought up to date with the plan's branch first. One that had already merged is run again on a new branch from the plan's branch as it now is, with the new signature in it. Either way the rule holds whichever fill finishes first. The note replaces `{note}` in the command, and is in `QUILT_NOTE`.
- This repeats for up to three rounds, since a fill that is run again may change a signature in turn. After that the plan stops and says so.

**A check that fails after a clean merge** is not settled at once. The failure is often a dependency on a fill that has not merged yet, which is what an outline is meant to prevent and cannot always. So the fill is parked, the other fills merge, and the parked one is merged again and checked again. The branch only moves to a commit whose check passed. A fill whose check still fails with every other fill merged is refused, with the check's output, and it is then for an agent or a person to settle. Plain code does everything before that point.

A fill whose command fails stops the plan: fills that finish after it are not merged, and nothing reaches the main line. A fill that leaves what was assigned to it unchanged is refused at its merge. A patch that was assigned and not filled is never merged past.

"Mentions" is textual: the function's name, of three letters or more, appears in the lines the fill added to a file that holds functions. Words in a changelog or a document do not count, since `get` or `request` there is prose. A fill that depends on the changed function without naming it is not updated.

Marker text in a plan file or in a script that writes an outline is not a patch: a file under a `plans/` directory and one named `*.plan.toml` are skipped when markers are read, since those files write markers as text.

Not built: resuming a plan part-way, adding or dropping patches while a plan runs, a check that a fill changed only what was assigned to it, and a merge of a code file's conflicting loose text (imports, for example) as the union of both sides. That last one would sometimes be right and sometimes duplicate a line, and a check does not always see the difference, so a conflict there goes to whoever settles it.

### Patches

A patch is a function that the plan's branch already has, with a stand-in body and a marker, assigned to the branch that will fill it. Nothing about it is special to a language, because quilt never writes or recognises the stand-in. Whoever plans the work writes it, in whatever the language uses: a raised "not implemented", a `todo!()`, a typed hole, a canned value. quilt only tracks the assignment.

1. **Outline.** An orchestrator or a person adds the functions with their signatures and stand-in bodies. It is not merged yet. A stand-in should work, not only compile: the signature, a doc comment with two or three example calls and their results, and a body that returns those results and fails clearly for anything else. Code that calls the function then builds and its tests run before the function is written, in every branch, and the agent that fills it has the examples to meet. It is ordinary code in the repository's language, so nothing here depends on a test or mocking library. This is guidance in the instructions given to agents ([llms.txt](llms.txt)); quilt does not enforce it, and it has not been measured.
2. **Assign.** `git quilt assign --for BRANCH PATH::NAME…` assigns each patch to a branch, all or none.
3. **Fill.** Each fill is a branch started from the plan branch. It replaces a stand-in with the real body. A fill changes a body only, so it merges into the plan branch unchecked and cannot collide with another fill.
4. **Close.** Merging a fill releases its assignment. When none is left, the plan branch merges into the main line, as one change.

A patch is better found by a marker than by a path and a name, which a rename or a move breaks. The marker `quilt:patch ID [for BRANCH] [generated]` is plain text in a comment inside the function (its doc comment or a body comment), so it needs no per-language code. quilt finds it with `git grep` on a tree, which works on any branch without a checkout. The ID is the identity: wherever the marker is, the patch is. The unit finder only names the function that holds a marker, for a message; with no grammar, or outside any function, the answer is the file and line. Open means the marker is present, and filled means a branch removed it. Rules:

- A branch assigned a patch, by `for BRANCH` or by the plan file's `patches`, is refused at merge while its marker is present.
- A merge into the main line is refused while any marker is in the merged result.
- A branch that removes a marker assigned to another branch is refused, until that assignment is released (`git quilt unlock --for BRANCH`, or by removing the `for` words).
- Renaming, moving or re-signing is allowed to any branch. A signature change takes the checked path as before.

Edge cases. A marker inside a string literal counts, because quilt does not read the language. Two markers with one ID are one patch in two places, open until both go. A file marked `linguist-generated` in `.gitattributes` is not searched, which keeps documentation and vendored text from being read as patches. A formatter that wraps the comment so that the ID leaves the line hides the marker. Changing an ID is a removal and an addition.

So there are two levels of merge. Fills merge into the plan in any order, and the plan merges into the main line once. The main line never carries a stand-in, and a plan with a patch still open is refused.

`git quilt status` lists each patch as not written yet, open, or being filled, and under each branch the open patches found by marker, with where each now is and who it is for.

The survey says how much of real work has this shape.

| In 500 commits | flask | ripgrep |
|---|---|---|
| Touch no function, method or class | 52.4% | 55.8% |
| Fill bodies only | 23.8% | 21.8% |
| Add a function new to the tree | 3.6% | 8.4% |
| Change or remove a signature | 20.2% | 14.0% |
| Pairs where the later commit uses a function the earlier one added | 4 of 3,472 | 2 of 3,472 |

Between 80% and 86% of commits change no signature. The last row is small because these are maintenance histories, where work is rarely planned as outline-then-fill. It says the paradigm has to be chosen by whoever plans the work, and does not arise by itself.

What a fill's merge does not promise: that the body is right. A wrong body is wrong about itself, and is found the way it would be in any workflow. It does not invalidate another branch's work, which is the only thing quilt's check is for. Where a repository's check command is a proof checker, a signature can carry a proof obligation and the check is proof; quilt does nothing special to get it.

Not built: a check that a branch filling a patch changed only what was assigned to it, and anything that re-plans when a fill turns out to need a different signature. Today that case is a signature change, which takes the checked path.

### Fitting in

quilt works at the level of files and processes, underneath the agent. It does not look at prompts, plans, specifications or roles, and has no knowledge of any particular method or tool.

- `git quilt brief` prints a briefing for an agent. It lists what the repository already has (rule files, tool directories, pipelines, check commands) and tells the agent to keep following it. Inside a view it says so and tells the agent to work as usual; outside, it says how to start work on a branch. The agent does the fitting in.
- The check command comes from the repository: an executable `check` or `test` script, a Makefile target, or a command quoted in a rule file. Where none is found, `merge` says the result was not checked.
- `git quilt init` reports what was found and writes nothing.
- `git quilt mcp` serves the same functions as tools over the Model Context Protocol, for an agent with no shell. It is an adapter and holds no state. Other agent protocols would be further adapters of the same size; none has been looked at.
- quilt needs no install: `uvx --from git+https://github.com/drksci/quilt git-quilt …` runs any command from a cache.

### What an agent cannot do from where it is

A process cannot be moved into a view after it has started. The overlay exists only for processes started inside it.

- An agent started with `git quilt run BRANCH -- AGENT` is inside, and needs nothing else.
- An agent that is already running, or a subagent that shares its parent's process, is outside. It changes a branch through commands (`git quilt run BRANCH -- sh -c 'cat > PATH' < NEWFILE`) or through the tool server, and must not edit the checkout with its own file tools. A view with a real path (`--tier clone` or `--tier copy`) is the other way: its directory can be edited directly.

This is the main limitation. Whether harnesses can be made to start each subagent as its own process inside a view has not been looked at.

A WebAssembly sandbox was considered for isolation and rejected: build and test tools are native processes and cannot run in one. It may suit packaging the code that finds functions.

## Two rules for building it

quilt is one Rust program, `git-quilt`. It runs `git` for everything about the repository and loads a tree-sitter grammar when it first meets a language.

Derive, do not hand-write. Language detection, grammars and the definition of a function all come from tree-sitter. Check commands come from the repository. A new language costs nothing.

Start coarse and refine on evidence. Every capability has a fallback that is correct and merely less parallel: a whole file as one piece, a plain copy where copy-on-write is missing, Git's own merge where a finer one is unbuilt, a full check where affected tests are unknown. The finer tier is built when a measurement shows the coarse one is the bottleneck.

Two things in earlier drafts were dropped on that rule. A splice that lifts single functions between trees is not built, because Git's three-way merge already combines changes to different functions in one file, and nothing yet shows where it falls short. Locks before every edit are not built, for the reasons under "Locks and assignments".

## Measuring it

The figures so far are in [status.md](status.md). The plan has three layers, cheapest first.

1. **Survey** (built). Reads history and reports collisions by file, by function and by kind of file, and the rate of signature changes.
2. **Replay** (not built). Takes real commits, breaks them into edits to single functions and pushes them through views and `merge` concurrently in shuffled orders. It passes when the final tree matches history and the check is green after every merge. It would also show where Git's merge refuses changes that touch different functions, which is the evidence a finer merge would need. This tests the mechanism and is not a benchmark.
3. **Live runs** (not built). A task is a starting commit, a prompt, the observables and the scoring. Arms run on the same model, agent count and token budget: one agent serially, a worktree per agent, a shared tree with no coordination, and quilt. Observables are hidden-test pass rate, time to green, tokens, time blocked, lost swaps, tokens spent on edits that never merged, and time the branch spent red. Results are reported with the run count and the raw traces kept.

Tasks come in three shapes: disjoint work, a shared file, and a forced signature change.

## Known risks

- The kernel documentation says that changing the lower layer of a mounted overlay is not allowed and that the result is undefined. The lower layer is the main checkout, and a merge into the main line updates its files. An idle view is put right the next time it is entered. A view with a command running at that moment is exposed, and the effect has not been tested.
- A long agent session holds its mount for the whole session, which widens that window, and saves only when it ends. A crash before then leaves the work in the view's files, where the next command finds and saves it. Saving at intervals during a session is not built.
- Outside Linux a view has a path of its own. Rewriting recorded paths fixed the one case tried (an editable Python install). Paths inside binary files, and caches keyed on a hash of the path, are not fixed, and such a cache is rebuilt in the view.
- A clone is made per file. A dependency tree of 100,000 files needs 100,000 clones; 10,141 files (`node_modules`) were cloned in 0.31 to 0.35 s on XFS. APFS has not been measured.
- Inside the overlay's namespace the command runs as user 0. Some tools refuse to run as root.
- Unprivileged user namespaces can be switched off by a distribution or a container runtime. Where they are, the overlay tier is unavailable and the coarser tiers apply. How common that is has not been checked.
- A check that passes with the main checkout's dependencies may be wrong when the branch changes the dependencies themselves. The view shares what is installed, and a branch that edits a manifest has to install inside its view.
- A merge that changes a signature runs one full check, and such merges are serialised by it. Batching them, or selecting affected tests, may be needed.
- Reading a change's shape from syntax misses what syntax does not show: a body that changes behaviour others rely on, or a signature in a language whose grammar yields no functions. Such a change merges unchecked.
- Every unmerged local branch counts as in flight, so a repository with many old branches gets a noisy and slow `status`.
- A function is identified by its name, so a rename reads as a removal and an addition. The one exception is an assignment by name, which follows a rename of a function with the same body.
- Native Windows is not supported, because `git quilt` starts commands with `sh` and takes file locks with `fcntl`; it refuses to run and says to use WSL 2. WSL 2 should give the overlay view, which is read from the kernel configuration and not run.
- More than one repository is not designed. A change that spans repositories would need a branch in each and a merge that moves them together, and Git has no compare-and-swap across repositories.

## Platform facts

Checked against the sources on 2026-11-28.

- **Unprivileged overlayfs.** Linux 5.11 allows overlayfs to be mounted by a process holding `CAP_SYS_ADMIN` in the user namespace that owns its mount namespace ([Linux 5.11](https://kernelnewbies.org/Linux_5.11), [user_namespaces(7)](https://man7.org/linux/man-pages/man7/user_namespaces.7.html)). The `userxattr` option stores overlay metadata in `user.overlay.` attributes, for unprivileged mounts. Lower layers may be shared between mounts; an upper or work directory may not ([overlayfs](https://docs.kernel.org/filesystems/overlayfs.html)). Observed here on Linux 6.18, as root and as an unprivileged user.
- **Changes beneath an overlay.** "Changes to the underlying filesystems while part of a mounted overlay filesystem are not allowed." The behaviour is undefined, though it will not crash or deadlock (same page).
- **The overlay view is Linux only.** overlayfs and user namespaces are Linux features, so macOS and other systems get a clone or copy view. The macOS job in CI (`.github/workflows/check.yml`) runs the tests with the overlay tests skipped; it does not exercise an overlay.
- **fuse-overlayfs** is an overlay implementation in FUSE for rootless containers, maintained under the `containers` organisation, for kernel 4.18 or later ([repository](https://github.com/containers/fuse-overlayfs)). It is a possible tier for older kernels and is not built.
- **Reflinks on Linux.** `FICLONE` needs both files on one filesystem and fails where the filesystem lacks support ([ioctl_ficlone(2)](https://man7.org/linux/man-pages/man2/ioctl_ficlone.2.html)). Btrfs supports it ([Btrfs](https://btrfs.readthedocs.io/en/latest/Reflink.html)) and XFS enables it by default ([mkfs.xfs(8)](https://man7.org/linux/man-pages/man8/mkfs.xfs.8.html)). No primary source was read for ext4. Observed here: `cp --reflink=always` on ext4 fails with "Operation not supported".
- **APFS clones.** `clonefile(2)` appeared in OS X 10.12 and needs source and destination on one filesystem. Its manual says "Cloning directories with these functions is strongly discouraged. Use copyfile(3) to clone directories instead" ([clonefile(2)](https://keith.github.io/xcode-man-pages/clonefile.2.html)). `copyfile(3)` with `COPYFILE_CLONE` and `COPYFILE_RECURSIVE` clones each entry, and not atomically ([copyfile(3)](https://keith.github.io/xcode-man-pages/copyfile.3.html)). `cp -c` uses `clonefile(2)` and falls back to copying ([cp(1)](https://keith.github.io/xcode-man-pages/cp.1.html)). There is no supported clone of a whole tree in one call. Nothing here has been run on macOS.
- **Git.** `git update-ref` stores a new value only after verifying that the ref holds the old one, and an all-zero old value requires that the ref does not exist ([git-update-ref](https://git-scm.com/docs/git-update-ref)). Linked worktrees share refs and objects and keep their own HEAD and index ([git-worktree](https://git-scm.com/docs/git-worktree)). `GIT_INDEX_FILE` names an alternate index ([git](https://git-scm.com/docs/git)).

## Related work

Each entry was read at the linked page on 2026-11-28. Absence of a feature means it was not found on the pages read.

### A directory per agent

- [`git worktree`](https://git-scm.com/docs/git-worktree): several working trees on one object store. The mechanism under most of what follows.
- [Claude Code worktrees](https://code.claude.com/docs/en/worktrees): `claude --worktree` makes a worktree and a branch. "A worktree is a fresh checkout, so initialize your development environment there"; a `.worktreeinclude` file copies ignored files.
- [Cursor worktrees](https://cursor.com/docs/configuration/worktrees): setup commands per worktree; the page advises against symlinking dependencies in. Keeps the newest 25.
- [Codex app worktrees](https://learn.chatgpt.com/docs/environments/git-worktrees): keeps the 15 most recent and saves a snapshot of the work before deleting one.
- [treehouse](https://github.com/kunchenguid/treehouse): a pool of reusable worktrees per repository, so a returned slot keeps its dependencies and build cache. An opt-in APFS mode clones large tracked files and does not share dependency directories. A [fork](https://github.com/remo5000/treehouse) leases worktrees from several repositories into one workspace directory, which is the only multi-repository support found.
- [treehouse-worktree](https://github.com/mark-hingston/treehouse-worktree): a different project of a similar name. Worktree per agent with expiring locks, and an MCP server.
- [Worktrunk](https://worktrunk.dev/): worktree per branch, with dependency and build directories shared by copy-on-write on APFS, Btrfs and XFS, and a merge command.
- [git-worktree-runner](https://github.com/coderabbitai/git-worktree-runner): copies files by pattern and runs a hook such as `npm install`. Archived in November 2026.
- [claude-squad](https://github.com/smtg-ai/claude-squad), [Sculptor](https://github.com/imbue-ai/sculptor), [Conductor](https://www.conductor.build/docs/), [Vibe Kanban](https://github.com/BloopAI/vibe-kanban) (sunsetting): applications that run agents side by side, each in its own workspace and branch.
- [Jujutsu workspaces](https://docs.jj-vcs.dev/latest/working-copy/): several working copies on one repository, each a directory.
- [container-use](https://github.com/dagger/container-use): a container and a branch per agent.

### One tree

- [GitButler](https://docs.gitbutler.com/ai-agents/parallel-agents): several branches applied to one working directory, with each agent's commits sorted onto its branch. Closest to quilt in dropping the directory per agent. Its page states that agents "share one filesystem, dependency install, generated files, and app state" and that this "is not runtime isolation".

### Copy-on-write filesystems

- [AgentFS](https://docs.turso.tech/agentfs/guides/overlay): the host directory as a read-only base with a SQLite file as the written layer, over FUSE on Linux and NFS on macOS. The written layer is outside Git, and changes are applied back by hand or script.
- [BranchFS](https://github.com/multikernel/branchfs): a FUSE filesystem with copy-on-write branches over a directory. No relation to Git is stated.

### Merging

- [GitHub merge queue](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/managing-a-merge-queue): tests each pull request with the latest base and the requests ahead of it, and merges in order.
- [bors-ng](https://github.com/bors-ng/bors-ng): tests a merge on a staging branch, in batches, then fast-forwards. Archived in April 2024.
- [Mergiraf](https://mergiraf.org/): a merge driver for Git that parses the revisions with tree-sitter.
- [Jujutsu](https://github.com/jj-vcs/jj): the working copy is a commit, descendants are rebased automatically, and conflicts are recorded in commits.
- [Pijul](https://pijul.org/): independent changes apply in any order with the same result. [Darcs](https://darcs.net/Features) is patch-based; that it commutes patches was not confirmed at a page that loaded.

### Unfinished programs and specifications

Hazel and GHC call an unfinished part of a program a typed hole. quilt calls it a patch, after a patchwork quilt.

- [Hazel](https://hazel.org/): incomplete programs type-check and run.
- [GHC typed holes](https://downloads.haskell.org/ghc/latest/docs/users_guide/exts/typed_holes.html): a hole is an error unless `-fdefer-typed-holes` is given.
- [Bend 2](https://github.com/bendlang/bend): a young proof-checked language (its README says to expect bugs). A person states laws in `LAWS.bend`, "each an open claim: the human writes it, the AI does not touch it", and an agent proves them in `PROOF.bend`. `?TODO` leaves a goal open, a law left open in one file may be filled in another, and `bend PROOF.bend` is the gate that passes only when every law holds. Read from its README and guide; nothing was run.
- Lean's `sorry` was listed here before. Its definition was not read, so it is left out.

How these bear on quilt is in "Patches" above. quilt cannot depend on any one such language, because it has to work on existing repositories in any language. They show what a strong check command buys, and quilt's part is to run it at the right moment.

### What was not found

On the pages read, no tool:

1. gives each agent the repository at its own path, as an overlay over the main checkout's dependencies, with the work saved to a branch and the directory disposable;
2. pairs a kernel overlay on Linux with clones on macOS;
3. judges overlaps between branches in flight below the level of the file, with a rule per kind of file.

This is absence in what was read, and several tools were not read: par, uzi, ccmanager, Nimbalyst, Superset, Emdash, boq, Sapling's virtual filesystem, git-branchless and Graphite. boq is reported to use overlayfs and should be read before any statement of novelty for points 1 and 2.

The parts that others already do well are worth noting. Worktrunk shares dependency directories by copy-on-write without a mount, and treehouse's pool keeps warm worktrees. On macOS, where quilt has no overlay, a quilt clone view is close to what those tools make. GitButler is the nearest in spirit, and differs in sharing one filesystem between agents where quilt gives each its own.
