# Changelog

Three agents finish three different changes, and each adds its line to the end of `CHANGES.md`. Two of them also add a dependency to `requirements.txt`. With a worktree each, every merge after the first conflicts. With quilt, every line is kept.

<picture><source media="(prefers-color-scheme: dark)" srcset="img/conflict-dark.svg"><img alt="Four agents add to one file and one changelog. With a worktree each, merges conflict in the changelog and are settled by hand. With quilt the file is four patches, each agent fills its own, and no merge conflicts. As run on a small test repository." src="img/conflict-light.svg" width="100%"></picture>

## The scene

A small Python cache library. Three agents work on it at the same time: one adds a time-to-live to each entry, one makes `evict` return nothing for a missing key, one documents the module. Their code changes touch different functions and would merge cleanly. Their housekeeping does not: each was told, as most projects tell contributors, to add a line to the changelog, and two needed a new package.

Git sees three edits to the same last lines of one file, and stops.

## With a worktree each

```console
$ git merge agent-b   # after agent-a
CONFLICT (content): Merge conflict in CHANGES.md
CONFLICT (content): Merge conflict in requirements.txt
$ git merge agent-c   # on its own
CONFLICT (content): Merge conflict in CHANGES.md
```

Someone, a person or another agent run, now has to open each file, keep both sides and commit. With four or more agents this happens at almost every merge.

## With quilt

quilt reads `CHANGES.md` and `requirements.txt` as lists: files whose lines are entries that do not depend on their order. It reports the overlap while the agents work, marked `~`, meaning it can stand:

```console
$ git quilt status
overlaps
  ~ CHANGES.md::<top>  agent-a, agent-b, agent-c  entries commute
  ~ requirements.txt::<top>  agent-a, agent-b  entries commute
$ git quilt merge agent-a; git quilt merge agent-b; git quilt merge agent-c
Merged 'agent-c' into main as c928a7db. No tests needed: no signature changed.
$ cat CHANGES.md requirements.txt
- cache: keep a ttl with each entry
- cache: evict returns nothing for a missing key
- cache: document the module
pytest==8.2.0
orjson==3.10.3
redis==5.0.1
```

Each merge keeps the union of both sides. Nobody settles anything.

## What it shows

Most clashes between parallel changes are not in code. In two histories surveyed, treating list files this way removed most collisions between files ([Rules: kinds of file](rules.md#kinds-of-file)). The rule is in [Merging: kinds of file](layers/merging.md#kinds-of-file).

The list rule ignores where in the file a line sits. Two changes still conflict when one removes a line the other added or removed.

Source: [Scenario 7a](scenarios.md#7a-every-agent-adds-a-changelog-line-two-add-a-dependency-line), run on a small throwaway repository.
