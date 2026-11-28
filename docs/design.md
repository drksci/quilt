# Design

This page describes the model. `survey` is built, and task refs and views exist as a prototype. Everything else here is a design. [status.md](status.md) says which is which and holds the measurements.

## Problem

Several agents working on one repository collide on shared files. The usual answer is a worktree per agent, which has four costs.

1. Each worktree duplicates dependencies and build caches, or pays to install and build them again.
2. Checkouts drift from each other and from the main branch.
3. Work sitting in a worktree nobody returns to is lost.
4. Conflicts surface late, at merge, when the context that produced them is gone.

quilt aims to remove those costs on any existing repository, in any language, and to be unnoticed while doing it: plain Git, one checkout, and nothing new for an agent to type.

## Model

Git's object store is the layered filesystem. HEAD is the bottom layer. Each task is a layer above it, held as commits on a ref. The main checkout stays at HEAD and quilt never switches it or writes to it.

### Task

Every task has a ref from its first edit, under `refs/quilt/tasks/`. Each file edit becomes a commit on that ref, written with plumbing: the content becomes a blob, a private index turns the task's last tree plus that blob into a new tree, `git commit-tree` makes the commit, and `git update-ref` moves the ref only if it still holds the value that was read. The checkout, its index and HEAD take no part.

A task reads its own ref over HEAD: a file comes from the task's last commit, and a task with no edit yet reads HEAD.

This removes the lost-work failure. Unfinished work is a commit on a named ref from the first edit. It can be listed, diffed, pushed, opened as a pull request, or picked up by another agent.

Prototype: `git quilt write` and `git quilt read`. A write takes 21 to 29 ms.

### View

Tests and builds are native processes that need real files, so a task's tree is made real on demand. A view is that tree on disk together with the main checkout's untracked files, which is where the dependencies and build output are. The ref is the truth and a view is a cache of it: deleting a view loses nothing that was committed to the ref.

A view is a linked Git worktree whose files are borrowed, not checked out. The tracked files are then reset to the task's commit, which rewrites only those that differ from the main checkout. There are three tiers, finest first.

| Tier | Where | How the files arrive | Cost to make |
|---|---|---|---|
| overlay | Linux 5.11 or later | overlayfs mount over the main checkout, in a user and mount namespace | about 20 ms measured, independent of size |
| clone | APFS on macOS; Btrfs and XFS on Linux | copy-on-write clone of each file | one clone per file; not measured |
| checkout | anywhere | `git worktree add` | a checkout, then installing or building the dependencies |

The overlay is mounted on the main checkout's own path, and only the command's namespace sees it. Every absolute path recorded in a virtual environment or a build cache therefore leads into the view. Several tasks can each have a mount at that one path at the same time.

Views live under `.git/quilt/views/`, so nothing appears in the working tree.

Prototype: `git quilt run TASK -- COMMAND`. The clone tier has not run anywhere yet.

### Unit

A unit is the smallest thing that can be claimed. It is found by one rule: a syntax node with a name and a body. Tree-sitter grammars share those field names across most languages, so the rule needs no per-language code. A unit has an edge (the text before the body: name, parameters, return type) and an interior (the body, with nested units cut out). Text in no unit, such as imports, is the file's loose text. A file with no grammar is a single surface.

Units are addressed as `path::Outer.inner`.

### Kinds of shared surface

Unit claims alone remove about 8% of file collisions in the two histories surveyed. Most contention is not on code units, so each kind of surface has its own rule.

| Kind | Examples | Rule | Measured |
|---|---|---|---|
| Code unit | function, method, class | claim | yes |
| List | changelog, manifest, workflow file, import block | entries commute; merge as a set of lines, no claim | yes, as an upper bound |
| Derived file | lockfile, generated code | never merged; regenerated at land | counted, and no generator was run |
| Opaque | binary, very large file | claim the whole file | yes |

With all four rules, 77% (flask) and 90% (ripgrep) of file collisions go away in the survey. The list figure ignores the position of a line and the derived figure assumes regeneration works, so both are upper bounds.

### Claim

A claim is a lease on a unit, stored as a ref under `refs/quilt/claims/`. `git update-ref` with an all-zero old value creates a ref only if it does not exist, so the ref is the lock and no server is involved. A second claim on the same unit is refused with the holder's name. Claims expire, so a crashed agent does not hold a unit forever.

Changing an edge widens the claim to the units that call it. Only agents in that neighbourhood wait.

### Land

A land takes a task's ref and:

1. re-splices its units onto the current HEAD, which is clean by construction because nobody else could hold those units; merges its list surfaces as sets; and regenerates its derived files;
2. runs the repository's own check command in a view of the result;
3. moves the main branch with `git update-ref`, giving the old value, so the move fails if the branch changed in the meantime;
4. releases the claims.

Other tasks' unfinished edits cannot affect the verdict, because they are not in HEAD. A lost swap repeats from step 1.

### State

Everything quilt knows is a ref under `refs/quilt/`: tasks, claims, and later whatever else has to be shared. Nothing is written to the working tree, and there is no database or dotfile. The state can be listed and inspected with ordinary Git commands, and shared between machines with a refspec such as `refs/quilt/*:refs/quilt/*`.

Git notes can attach data to any object, including a blob. If a cache of parsed units is ever needed, a note keyed by blob id never goes stale, because the id is the content. No such cache is built, because no measurement shows a need.

What is local and disposable lives under `.git/quilt/`: the views.

### Entering and leaving

Leave no trace. quilt takes effect by being in the command that starts the work, and stops when that command exits. It does not edit the repository's files, its Git hooks or its configuration, and it does not edit a harness's settings. Its only persistent marks are refs under `refs/quilt/` and a cache under `.git/quilt/`, and deleting both returns the repository to what it was.

The entry is a subshell, in the way `git` and `gh` wrap a command. `git quilt run TASK` opens a shell in the task's view, and `git quilt run TASK -- AGENT` starts an agent there. On Linux the shell, the agent and every tool they start see the task's files at the main checkout's path. Reads, searches and shell commands need no proxy, because the files are simply there, and this holds for any harness and for any method layered on one. When the process exits the mount is gone.

Edits made inside the view still have to reach the task's ref. There are two tiers.

- Coarse: commit the changed files to the ref when the command exits, and at intervals. This needs nothing from the harness.
- Fine: a hook on the harness's file tools, supplied for that one run, so that each edit is a commit and a claim can be checked before the write. A hook's refusal carries the next step in its message, which is how guidance reaches an agent without a standing prompt.

The subshell exists in the prototype. Neither tier of carrying edits back is built, so today an edit made inside a view stays in the view.

What a hook can do was checked for one harness. In Claude Code ([hooks reference](https://code.claude.com/docs/en/hooks), read in part on 2026-11-28) a `PreToolUse` hook can replace a tool call's input with `updatedInput` or deny it with a reason that is shown to the model; a `PostToolUse` hook can replace the output the model sees; hooks fire for subagents' calls, which carry an `agent_id`; and `SessionStart` can add context. The page names Bash, Edit and Write for rewritten input and does not list Read, Grep or Glob. How to supply hooks for a single run without writing a settings file was not checked. Codex, Cursor and Gemini CLI were not checked.

A WebAssembly sandbox was considered for isolation and rejected: build and test tools are native processes and cannot run in one. It may suit packaging the unit splitter.

Not decided:

- Holding a mount for a whole agent session, when the files beneath it must not change (see Known risks).
- The entry on macOS, where there is no mount namespace and a view has a path of its own.

### Seeing it, and calling it

One set of functions has three faces, coarsest first.

- Plain commands that print text, and JSON with `--json`. Any agent with a shell can use them, and nothing has to be configured. This is the base tier.
- `git quilt mcp`, the same functions as tools over the Model Context Protocol on stdio, for a harness that prefers tool calls. It is an adapter and holds no state. Other agent protocols would be further adapters of the same size; none has been looked at.
- A page written for an agent, [agents.md](agents.md), so that one sentence with its address is enough to start.

`git quilt status` is the picture: each task as a branch off the main line, the surfaces it touches by kind, and the overlaps between tasks, marked as colliding or as able to stand under the kind's rule. `git quilt init` is the first look at a repository. It reports the view tier, the dependency directories views will share, the rule files and the check commands it found, and writes nothing.

quilt needs no install. `uvx --from git+https://github.com/drksci/quilt git-quilt …` runs any command from a cache. Git finds `git quilt` only when `git-quilt` is on the path, which an install provides and which is optional.

Built as a prototype: `status`, `init`, `mcp` and the page. Not built: a graphical or browser view. The tool server has been exercised with hand-written requests only.

### Working with what is already there

quilt sits below the agent, at the level of files and processes. It has no opinion on prompts, plans, specifications or roles, so a method that drives agents through those is unaffected.

It reads what a repository already declares and adds no format of its own.

- The check command comes from the repository: its scripts, manifests and agent instruction files such as `AGENTS.md`.
- Derived files are recognised by `.gitattributes`, generator notices and lockfile names.
- Grammars and the unit rule come from tree-sitter.

Discovery of the check command is not built, and which instruction files to read has not been surveyed.

### More than one repository

Not designed. The model is per repository. A task that spans repositories would need one ref in each and a land that moves them together, and Git has no compare-and-swap across repositories.

## Two rules for building it

Derive, do not hand-write. Language detection, grammars and the definition of a unit all come from tree-sitter. Check commands come from the repository. A new language costs nothing.

Start coarse and refine on evidence. Every capability has a fallback that is correct and merely less parallel: a whole file as one surface, a plain checkout where copy-on-write is missing, a full check where affected tests are unknown, a commit at exit where there is no hook. The finer tier is built when a measurement shows the coarse one is the bottleneck.

## Speed

The measurements are in [status.md](status.md). Three points follow from them.

- Surveying 500 commits takes 7.6 s, of which 5.6 s is tree-sitter parsing and querying in native code. Rewriting quilt in a compiled language would save at most the remaining 2 s there.
- The path that will run on every tool call is short: 65 ms to start the command and 21 to 29 ms to write an edit as five Git processes. If hooks make that latency noticeable, the first step is fewer processes (one `git update-index` and `git mktree` in place of a whole-tree index), and the second is a compiled entry point. Neither is justified until hooks exist and are timed.
- A view costs about 20 ms to make and adds no measurable time to a command.

## Measuring it

Three layers, cheapest first.

1. **Survey** (built). Reads history and reports collisions by file, by unit and by kind of surface, and the edge-change rate.
2. **Replay** (not built). Takes real commits, breaks them into unit edits and pushes them through `claim` and `land` concurrently in shuffled orders. It passes when the final tree matches history and the check is green after every land. This tests the mechanism and is not a benchmark.
3. **Live runs** (not built). A scenario is a starting commit, a prompt, the observables and the scoring. Arms run on the same model, agent count and token budget: one agent serially, a worktree per agent, a shared tree with no coordination, and quilt. Observables are hidden-test pass rate, time to green, tokens, time blocked, lost swaps, tokens spent on edits that never landed, and time the branch spent red. Results are reported with the run count and the raw traces kept.

Scenarios come in three shapes: disjoint work, a shared surface, and a forced edge change.

## Known risks

- The splice has to lift a unit out of one tree and place it on a different head. Land rests on this and it is unbuilt.
- The kernel documentation says that changing the lower layer of a mounted overlay is not allowed and that the result is undefined. The lower layer is the main checkout. quilt never writes to it, and a person or a package manager might. A mount held for a whole agent session widens that window.
- After a land moves the main branch, the main checkout is behind it. Updating the checkout writes to the lower layer of every live overlay. Who updates it, and when, is not decided.
- macOS has no mount namespace, so a clone view has a path of its own. With the view at another path on Linux, flask's editable install imported the main checkout's code. The same fault is expected on macOS for anything that records an absolute path.
- An APFS clone is made per file. A dependency tree of 100,000 files needs 100,000 clones, and the time has not been measured.
- Inside the overlay's namespace the command runs as user 0. Some tools refuse to run as root.
- Unprivileged user namespaces can be switched off by a distribution or a container runtime. Where they are, the overlay tier is unavailable and the coarser tiers apply. How common that is has not been checked.
- One full check per land serialises the agents. Batching lands, or selecting affected tests, will probably be needed.
- A command in a view may change tracked files (a formatter, a lockfile). Nothing carries those back to the ref yet.
- A write reads the whole tree into an index, so its cost grows with the repository. The largest tried has 3,023 files.
- Unit identity is by name, so a rename reads as a removal and an addition.
- Windows has not been considered beyond the checkout tier.

## Platform facts

Checked against the sources on 2026-11-28.

- **Unprivileged overlayfs.** Linux 5.11 allows overlayfs to be mounted by a process holding `CAP_SYS_ADMIN` in the user namespace that owns its mount namespace ([Linux 5.11](https://kernelnewbies.org/Linux_5.11), [user_namespaces(7)](https://man7.org/linux/man-pages/man7/user_namespaces.7.html)). The `userxattr` option stores overlay metadata in `user.overlay.` attributes, for unprivileged mounts. Lower layers may be shared between mounts; an upper or work directory may not ([overlayfs](https://docs.kernel.org/filesystems/overlayfs.html)). Observed here on Linux 6.18, as root and as an unprivileged user.
- **Changes beneath an overlay.** "Changes to the underlying filesystems while part of a mounted overlay filesystem are not allowed." The behaviour is undefined, though it will not crash or deadlock (same page).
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

### Landing and merging

- [GitHub merge queue](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/managing-a-merge-queue): tests each pull request with the latest base and the requests ahead of it, and merges in order.
- [bors-ng](https://github.com/bors-ng/bors-ng): tests a merge on a staging branch, in batches, then fast-forwards. Archived in April 2024.
- [Mergiraf](https://mergiraf.org/): a merge driver for Git that parses the revisions with tree-sitter.
- [Jujutsu](https://github.com/jj-vcs/jj): the working copy is a commit, descendants are rebased automatically, and conflicts are recorded in commits.
- [Pijul](https://pijul.org/): independent changes apply in any order with the same result. [Darcs](https://darcs.net/Features) is patch-based; its claim to commuting patches was not confirmed at a page that loaded.

### Programs with holes, and specifications

- [Hazel](https://hazel.org/): incomplete programs type-check and run.
- [GHC typed holes](https://downloads.haskell.org/ghc/latest/docs/users_guide/exts/typed_holes.html): a hole is an error unless `-fdefer-typed-holes` is given.
- [Bend 2](https://github.com/bendlang/bend): a young proof-checked language (its README says to expect bugs). A person states laws in `LAWS.bend`, "each an open claim: the human writes it, the AI does not touch it", and an agent proves them in `PROOF.bend`. `?TODO` leaves a goal open, a law left open in one file may be filled in another, and `bend PROOF.bend` is the gate that passes only when every law holds. Read from its README and guide; nothing was run.
- Lean's `sorry` was listed here before. Its definition was not read, so it is left out.

These bear on quilt in three ways, none of them built.

- An edge is a small specification and an interior is a hole. A unit could be claimed before it exists, by writing its edge alone, so that tasks which call it proceed against the signature while another task fills the body. Whether a stubbed tree passes a repository's check depends on the language, so this is a finer tier and needs a measurement first.
- The land gate is whatever the repository's check command is. In a repository that carries proofs, the gate is proof, and quilt does nothing special to get it.
- A file that only a person may change, as Bend's laws are, is a standing claim held by that person. Claims can express that without a new mechanism.

quilt cannot depend on any one such language, because it has to work on existing repositories in any language. They show what a strong check command buys, and quilt's part is to run it at the right moment.

### What was not found

On the pages read, no tool:

1. stores a task's edits as commits on a hidden ref, written without a checkout;
2. makes a copy-on-write view for a command, over the main checkout's dependencies, with the edits living in Git and not in the view;
3. pairs a kernel overlay on Linux with clones on macOS;
4. decides collisions below the level of the file.

This is absence in what was read, and several tools were not read: par, uzi, ccmanager, Nimbalyst, Superset, Emdash, boq, Sapling's virtual filesystem, git-branchless and Graphite. boq is reported to use overlayfs and should be read before any claim of novelty for points 2 and 3.

The parts that others already do well are worth noting. Worktrunk shares dependency directories by copy-on-write without a mount, and treehouse's pool keeps warm worktrees. On macOS, where quilt has no overlay, a quilt clone view is close to what those tools make, and the difference that remains is that the ref holds the work and the directory is disposable.
