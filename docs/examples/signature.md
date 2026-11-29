# Signature

One agent changes how a function is called. Another, at the same time, writes new code that calls it the old way. Both branches merge cleanly, and with a worktree each the main line is left failing. quilt runs the check first, refuses the second merge, and says how to fix it.

<picture><source media="(prefers-color-scheme: dark)" srcset="img/breaks-dark.svg"><img alt="One agent changes a signature and another still calls the old one. With a worktree each, both merge and the main line fails. With quilt the checks run first, the other agent is out of date, updates, and merges. As run on a small test repository." src="img/breaks-light.svg" width="100%"></picture>

## The scene

The same small cache library. Agent A is tidying the API: it makes the `default` argument of `get()` keyword-only, so `cache.get(k, 0)` must now be written `cache.get(k, default=0)`. Agent B, in its own copy, is adding `report.py`, which calls `cache.get(k, 0)`.

Neither branch is wrong on its own. The break exists only in the combination, and Git merges text, not meaning: the two branches touch different lines, so Git has nothing to object to.

## With a worktree each

```console
$ git merge agent-a
Fast-forward
$ git merge agent-b
Merge made by the 'ort' strategy.
$ ./check
TypeError: get() takes 1 positional argument but 2 were given
```

The main line is broken, and the first anyone hears of it is the next test run, after both agents have gone.

## With quilt

quilt sees that agent A's branch changes a signature, `get()`, so that merge runs the repository's check first. Agent B's branch is then out of date with respect to `get()`, so its merge runs the check too, on the combined result, and the check fails:

```console
$ git quilt merge agent-a
Merged 'agent-a' into main as 9da4bc40. Tests passed first (`./check`): it changes get().
$ git quilt merge agent-b
git quilt: 'agent-b' merges cleanly, and the check `./check` then fails, so nothing was merged.
TypeError: get() takes 1 positional argument but 2 were given
Fix it on the branch: bring it up to date with `git quilt run agent-b -- git merge main`, run the check there, and merge again.
$ git quilt merge agent-b   # after it updates and fixes the call
Merged 'agent-b' into main as 477cc46f. Tests passed first (`./check`): get() changed on main since it began.
```

The main line never held the broken combination. Agent B was told exactly what changed and the command that brings it up to date.

## What it shows

The check costs time, so quilt runs it only where it can matter. A branch that only changes bodies cannot break another branch's code, and in the two histories surveyed about four commits in five change no signature ([How it works](design.md#where-the-model-comes-from)). Those merge at once; the rest wait for the check. The rule is in [Merging: the check](layers/merging.md#the-check).

Source: [Scenario 5](scenarios.md#5-an-agent-changes-a-signature-that-another-agents-branch-calls), run on a small throwaway repository.
