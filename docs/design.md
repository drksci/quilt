# Design

This page describes the model. Only `survey` exists in code; everything else here is a design, and [status.md](status.md) says which is which.

## Problem

Agents working in parallel collide on shared files. The usual answer is a worktree per agent, which has four costs.

1. Each worktree duplicates dependencies and build caches.
2. Checkouts drift from each other and from the main branch.
3. Work sitting in a worktree nobody returns to is lost.
4. Conflicts surface late, at merge, when the context that produced them is gone.

## Model

HEAD is the truth and the working tree is a shared scratchpad. Every agent edits the same checkout in place. The tree may be half-edited at any moment, and that is allowed, because nothing is judged from the tree.

### Unit

A unit is the smallest thing that can be claimed. It is found by one rule: a syntax node with a name and a body. Tree-sitter grammars share those field names across most languages, so the rule needs no per-language code. A unit has an edge (the text before the body: name, parameters, return type) and an interior (the body, with nested units cut out). Text in no unit, such as imports, belongs to the file's own unit. A file with no grammar is a single unit.

Units are addressed as `path::Outer.inner`.

### Claim

A claim is a lease on a unit, stored as a ref under `refs/quilt/claims/`. Creating a ref is atomic in Git, so the ref is the lock and no server is involved. A second claim on the same unit is refused with the holder's name. Claims expire, so a crashed agent does not hold a unit forever.

Changing an edge widens the claim to the units that call it. Only agents in that neighbourhood wait.

### Branch first

Every task has a branch from its first edit, under `refs/quilt/tasks/`. quilt writes it with plumbing (a private index, `commit-tree`, `update-ref`): the task's commit is the current head with that task's claimed units spliced in. The branch is never checked out, so the working tree never switches.

This is what removes the lost-work failure. In-progress work is a commit on a named ref from the start. It can be listed, diffed, pushed, opened as a pull request, or picked up by another agent.

### Land

A land takes the task branch and:

1. re-splices its units onto the current head, which is clean by construction because nobody else could hold those units;
2. materialises that tree in a throwaway copy-on-write snapshot (APFS clone, reflink), so dependencies and build output come along at no cost;
3. runs the repository's own check command there;
4. moves the main branch with a compare-and-swap and releases the claims.

Other agents' unfinished edits cannot affect the verdict, because they are not in HEAD. A lost swap repeats from step 1.

### Agents

A harness hook claims the enclosing unit when an agent edits, and lands when the task ends. The agent types nothing new. For a person it is small commits on one branch.

## Kinds of shared surface

The first survey (see the README) showed that most contention in real history is not on code units. Three kinds are visible so far.

| Kind | Examples | Rule |
|---|---|---|
| Code unit | function, method, class | claim |
| Append-only list | changelog, registry of types, import block | entries commute; merge as a set, no claim |
| Derived file | lockfile, generated code | never merged; regenerated at land |

The second and third rows are conjectures drawn from which files were contested. They have not been measured.

## Two rules for building it

Derive, do not hand-write. Language detection, grammars and the definition of a unit all come from tree-sitter. Check commands come from the repository. A new language costs nothing.

Start coarse and refine on evidence. Every capability has a fallback that is correct and merely less parallel: a whole file as one unit, a temporary worktree where copy-on-write is missing, a full check where affected tests are unknown. The finer tier is built when a measurement shows the coarse one is the bottleneck. There is no parse cache on disk yet for that reason.

## Measuring it

Three layers, cheapest first.

1. **Survey** (built). Reads history; reports file against unit collisions and the edge-change rate.
2. **Replay** (not built). Takes real commits, breaks them into unit edits and pushes them through `claim` and `land` concurrently in shuffled orders. It passes when the final tree matches history and the check is green after every land. This tests the mechanism and is not a benchmark.
3. **Live runs** (not built). A scenario is a starting commit, a prompt, the observables and the scoring. Arms run on the same model, agent count and token budget: one agent serially, a worktree per agent, a shared tree with no coordination, and quilt. Observables are hidden-test pass rate, time to green, tokens, time blocked, lost swaps, tokens spent on edits that never landed, and time the branch spent red. Results are reported with the run count and the raw traces kept.

Scenarios come in three shapes: disjoint work, a shared surface, and a forced edge change.

## Known risks

- The splice has to lift a unit out of a dirty file and place it on a different head. Everything rests on this and it is untested.
- One full check per land serialises the agents. Batching lands, or selecting affected tests, will probably be needed.
- An agent reading the shared tree sees edits that may never land.
- Build caches that record absolute paths may not survive a snapshot.
- Unit identity is by name, so a rename reads as a removal and an addition.

## Related work

Listed from memory and not yet checked against the sources.

- Merge queues and bors: test against the current head, land serially.
- Mergiraf: a syntax-aware merge driver for Git built on tree-sitter.
- Jujutsu: the working copy is a commit; rebases are automatic.
- Darcs and Pijul: patches that commute.
- Typed holes and Lean's `sorry`: a program that checks while parts are unfilled.
