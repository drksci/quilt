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

This is a recorded run on WordPress, drawn from its log ([the figures](status.md#wordpress-seven-real-changes-both-ways)). The steps below take the same path more slowly, on a file of four small functions that can be read in full.

## The seven steps

<picture>
<source media="(prefers-color-scheme: dark) and (max-width: 640px)" srcset="img/flow-tall-dark.svg">
<source media="(max-width: 640px)" srcset="img/flow-tall-light.svg">
<source media="(prefers-color-scheme: dark)" srcset="img/flow-dark.svg">
<img alt="The request flows in seven steps: a request arrives; outline the shared patches; branch out, a view each; each agent fills its patch; merge each fill, no checks; only if a signature changes, checks run and callers update, then back to merging; the plan merges as one change. With a worktree each there is no outline, and each agent gets a full copy with its dependencies installed again." src="img/flow-light.svg" width="100%">
</picture>

A request goes through seven steps, and each step below says what quilt does and what it rests on. The agents work at once and every branch builds, because each sees the others' patches as working stand-ins.

### <picture><source media="(prefers-color-scheme: dark)" srcset="img/icons/info-dark.svg"><img alt="" src="img/icons/info-light.svg" width="20" height="20" align="top"></picture> 1. A request arrives

A person or an agent asks for a change. It can be as large as the WordPress request in the README, and it can touch several files that must agree. Deciding how to cut it up is a matter of judgement, so it is left to the person or the agent, and quilt takes the result.

<picture><source media="(prefers-color-scheme: dark)" srcset="img/request-dark.svg"><img alt="A request as it arrives, to WordPress: write one careful helper, wp_remove_surrounding_empty_script_tags(), and use it everywhere it is hand-written today, in six places. It is split into 4 parts." src="img/request-light.svg" width="100%"></picture>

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

On Linux a view is an overlay mount; the overlay view is Linux only, and macOS and other systems get a clone or copy view. On a Python project with its dependencies it takes about 0.04 s to make. After the project's tests have run in it, the view's own files come to 76 KB, and the filesystem reports about 6 MB more in use. Where the overlay is unavailable, a clone view (through the reflink-copy library, run on XFS and Btrfs) takes 0.6 to 0.9 s and 13 to 26 MB, and a plain copy about 230 MB. macOS and Windows are not verified. Native Windows is not supported, and quilt says to use WSL 2. [status.md](status.md) has the runs.

### <picture><source media="(prefers-color-scheme: dark)" srcset="img/icons/hole-dark.svg"><img alt="" src="img/icons/hole-light.svg" width="20" height="20" align="top"></picture> 4. Each agent fills its patch

An agent replaces its stand-in with the real body and deletes the comment. It sees the other patches as stand-ins that work, so its code builds and its tests run before they are filled. Two agents that add a line to the same changelog do not conflict, because a changelog is a list and quilt merges two additions to a list as the union of both.

<picture><source media="(prefers-color-scheme: dark)" srcset="img/views-dark.svg"><img alt="Four agents work at the same time, each in its own thin layer, each filling one patch and seeing the others as open patches." src="img/views-light.svg" width="100%"></picture>

### <picture><source media="(prefers-color-scheme: dark)" srcset="img/icons/join-dark.svg"><img alt="" src="img/icons/join-light.svg" width="20" height="20" align="top"></picture> 5. Merge each fill, no checks {#the-merge-rule-a-body-at-once-a-signature-checked}

A fill changes nothing that others depend on, so it merges as soon as it is done, with no checks.

<picture><source media="(prefers-color-scheme: dark)" srcset="img/bodies-dark.svg"><img alt="A branch that only fills a body merges into the main line at once, with no checks, because no signature changed." src="img/bodies-light.svg" width="100%"></picture>

**A body is the only thing in a function that no other code can depend on.** A branch that only fills bodies, adds functions or adds entries to a list merges at once, with no checks. A branch that changes or removes a signature has the repository's check command run on the result first. A branch that has fallen out of date is updated by its agent. A branch cannot merge with its own patch still open, a branch cannot remove another branch's marker, and the main line never carries an open patch.

### <picture><source media="(prefers-color-scheme: dark)" srcset="img/icons/update-dark.svg"><img alt="" src="img/icons/update-light.svg" width="20" height="20" align="top"></picture> 6. Checks run, callers update

<picture><source media="(prefers-color-scheme: dark)" srcset="img/breaks-dark.svg"><img alt="One agent changes a signature and another still calls the old one. With a worktree each, both merge and the main line fails. With quilt the checks run first, the other agent is out of date, updates, and merges. As run on a small test repository." src="img/breaks-light.svg" width="100%"></picture>

This step happens only when a branch changes a signature. That branch merges first, with the checks. Any branch whose code calls the function is out of date and is told what changed. Its agent updates it and runs again with a note, for up to three rounds, and then the branch merges as in step 5. The picture compares it with a worktree each, where both branches merge cleanly and the main line fails.

The refusal, as run, is [scenario 5](scenarios.md#5-an-agent-changes-a-signature-that-another-agents-branch-calls).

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

## A worked workflow: one helper, three callers

The first WordPress change in the benchmark is [one careful helper for stripping script tags](https://github.com/WordPress/wordpress-develop/commit/8c0adc93), used in six places. A plan adds the helper to `src/wp-includes/script-loader.php` with its final signature and a stand-in body, shown here with the marker quilt puts on the patch:

```php
function wp_remove_surrounding_empty_script_tags( $contents ) {
	// quilt:patch script.strip
	return $contents; // a stand-in, so everything that calls this already runs
}
```

The file loads with the stand-in in place, so the callers can be written against the signature straight away.

`git quilt plan` assigns the patch to one branch and starts four agents at once, each in its own view. One writes the real body and deletes the marker. The other three change the callers in other files: the Customizer manager, the archives and categories widgets, and `functions.php`, `theme.php` and the rest.

- The branches change different files, so they merge into the plan's branch as they finish, and none conflicts.
- If the agent filling the helper changed its signature, that branch would merge first and the repository's check would run on the result. Any branch whose added lines call the helper would be out of date, and its agent would update it and run again with a note saying which signature changed.
- When no patch is open, the plan's branch merges into the main line, once.

In the recorded run, with a script in place of each agent, both tools passed 207 of 207 withheld tests. Four worktrees added 414 MB and four set-ups, and quilt added 1 MB. [status.md](status.md#wordpress-seven-real-changes-both-ways) has the figures for all seven changes.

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

<picture><source media="(prefers-color-scheme: dark)" srcset="img/conflict-dark.svg"><img alt="Four agents add to one file and one changelog. With a worktree each, merges conflict in the changelog and are settled by hand. With quilt the file is four patches, each agent fills its own, and no merge conflicts. As run on a small test repository." src="img/conflict-light.svg" width="100%"></picture>

A worktree per agent gives each agent a full checkout. quilt gives each a view of the one repository.

| | A worktree per agent | quilt |
|---|---|---|
| Dependencies and build output | installed again in each | shared; the overlay view is made in about 0.04 s and holds under 1 MB; 1 MB on WordPress |
| Set-up for four workspaces on ripgrep | 33.2 s and 1,616 MB | 0.3 s and 1 MB |
| Conflicts in a shared changelog | found at merge, settled by an agent | list files merge as the union of both sides |
| A signature changed under another agent's code | merges cleanly, and the main line was left failing | the check command runs, and the other agent is told |
| Merge of a branch that changed no signature | 0.01 s for `git merge` | 0.2 to 0.4 s on a Python project |

The figures are in [status.md](status.md); the WordPress rows are one run each.

The changelog case, as run, is [scenario 7a](scenarios.md#7a-every-agent-adds-a-changelog-line-two-add-a-dependency-line).

### When not to use quilt

- quilt is alpha. It runs and is tested on Linux. The clone view has run on Linux (XFS and Btrfs) and not on macOS. Native Windows is not supported: `git quilt` says to use WSL 2.
- The WordPress benchmark used scripted agents, so it says nothing yet about real agents' cost or time. Other harnesses were not tried.
- An agent that is already running cannot be moved into a view. It must change files through `git quilt run`, or be started by it.
- Where unprivileged user namespaces are switched off, the overlay is unavailable and a slower view is used.
- A signature change runs one full check, and such merges wait for each other.
- Work that does not overlap gains little in time: on the WordPress changes quilt's time advantage came from not setting up four copies, and the two tools tied on one change (5.4 s each).

[status.md](status.md) lists what is not verified.

The exact rules are on [Rules and internals](rules).
