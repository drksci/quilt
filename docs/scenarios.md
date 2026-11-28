# Scenarios

Each case below was run twice on a small throwaway repository, once with a `git worktree` per agent and once with quilt, and the output shown is copied from those runs. Where quilt does not help, the table says so.

| # | Scenario | git worktree | quilt | State |
|---|---|---|---|---|
| 1 | Two agents fill the same patch | Conflict at the second merge | Shown in `status` while they work; the second updates, then merges | flagged |
| 2 | An agent removes another agent's patch | Merges; the marker is gone | Merge refused, naming the patch | handled |
| 3 | An agent says done and leaves the stand-in | Merges; the stand-in ships | Merge refused until the patch is filled | handled |
| 4 | The function holding a patch is renamed or moved | A comment in a file; an early fill conflicts | Patch found at its new place; an early fill conflicts as in Git | handled |
| 5 | A signature changes under another branch's caller | Both merge; the main line fails | Checks run first; the second merge is refused | handled |
| 6 | The main line's signature changed after a branch began | Merges; the main line fails | Same refusal; update, fix, merge | handled |
| 7a | Every agent adds a changelog line; two add a dependency | Conflict in each file | Union of both sides | handled |
| 7b | Two agents add an import to one file | Conflict | Conflict, shown early in `status` | flagged |
| 8 | Two agents change a lockfile | Conflict | Conflict; the lockfile is not regenerated | not handled |
| 9 | Two agents create the same new file | add/add conflict | Shown early; merge refused with a next step | flagged |
| 10 | One agent deletes or renames a file another edits | Delete conflicts; a rename is followed | Same results; `status` also marks the rename as a collision | flagged |
| 11 | An agent is killed mid-work | Edits stay as files in the worktree, uncommitted | Saved to the branch; saved by the next command if `git quilt` died too | handled |
| 12 | An agent abandons its branch | A directory and a branch stay | A view, a branch and an assignment stay; `clean` and `unlock` remove them | flagged |
| 13 | An agent installs a dependency in its view | Each worktree installs its own | Others and the main checkout do not see it, before or after merge | not handled |
| 14 | Tests need the same port or database file | Shared port and path collide | Same | same as Git |
| 15 | An agent runs a formatter over others' files | Conflicts | Shown early; conflicts, and no format-only rule | not handled |
| 16 | Two agents change the same binary file | Binary conflict | Shown early; merge refused with a next step | flagged |
| 17 | An agent runs git itself in its view | Works; `main` is refused | Works; `main` is refused; its own branches show as agents | same as Git |
| 18 | A person edits the main checkout, then a merge is made | Merge refused before it starts | Merge goes through; the main checkout files are not brought up to date | flagged |
| 19 | A plan stops part-way | No plan; a script of your own | Stops at the failed fill; resume by hand, nothing re-runs for you | not handled |
| 20 | A file and a function in it are assigned to different agents | Nothing to assign | Refused one way round, accepted the other | not handled |
| 21 | Disk and set-up time for N agents | A copy and an install each | 1 MB and 0.3 s for four on ripgrep, against 1,616 MB and 33.2 s | handled |
| 22 | An agent edits a file a person locked | Nothing stops it | Merge refused | handled |
| 23 | Two agents add a function at the end of one file | Conflict | Conflict; `status` says the additions commute | same as Git |

State says who has to act:

- **handled**: quilt prevents the problem, or refuses the merge and says what to do.
- **flagged**: quilt tells the agent or a person, who then settles it as in Git.
- **same as Git**: quilt neither helps nor gets in the way.
- **not handled**: a gap; the problem stays, or the advice quilt gives does not fit.

The quilt output is from commit `8c73c48` with other workers' uncommitted changes to the plan code in the working tree, so `plan` may differ from [usage](usage.md) and [how it works](design.md); hashes and timings differ on every run.

## Same code

### 1. Two agents fill the same patch

Two agents rewrite the body of `put()`. Git finds out at the second merge.

**git worktree**

```console
$ git merge agent-b
CONFLICT (content): Merge conflict in src/cache.py
```

**quilt**

```console
$ git quilt run agent-b -- …
git quilt: src/cache.py::put is assigned to 'agent-a', so this branch cannot merge with that change. Undo it, or ask for `git quilt unlock src/cache.py::put`.
git quilt: src/cache.py::put is also changed by 'agent-a'. The first to merge wins, and the other updates its branch with `git merge` inside its view.
$ git quilt status
overlaps
  ! src/cache.py::put  agent-a, agent-b  collide
$ git quilt merge agent-b
git quilt: 'agent-b' and plan both changed: src/cache.py.
Bring the branch up to date with `git quilt run agent-b -- git merge plan`, settle the conflicts there as in any Git merge and commit, then merge again.
```

*What to do:* Settle it in the second agent's view, as in any Git merge (`git quilt run agent-b -- git merge plan`), then merge again. To prevent it, assign the patch to one agent with `git quilt assign --for agent-a src/cache.py::put`; the first message above is that assignment warning agent B.

### 2. An agent removes a patch assigned to another agent

Agent B fills its own patch and also rewrites `put()`, which belongs to agent A, deleting A's `quilt:patch` line.

**git worktree**

```console
$ git merge agent-b
Fast-forward
 1 file changed, 2 insertions(+), 4 deletions(-)
$ git grep -n quilt:patch
# no output: both markers are gone, and nothing said so
```

**quilt**

```console
$ git quilt merge agent-b
git quilt: 'agent-b' removed the patch cache-put-ttl (src/cache.py::put), which belongs to 'agent-a'. Put its `quilt:patch cache-put-ttl` line back, or ask whoever started the plan to release it with `git quilt unlock --for agent-a`.
```

*What to do:* Put the `quilt:patch cache-put-ttl` line back, or release the patch with `git quilt unlock --for agent-a`. The run itself prints no warning; the refusal comes at merge.

### 3. An agent says it is done but leaves the stand-in

Agent A edits a comment in `evict()` and reports success. The stand-in that raises `NotImplementedError` is still there.

**git worktree**

```console
$ git switch main; git merge plan; grep -n 'quilt:patch\|NotImpl' src/cache.py
16:    # quilt:patch cache-evict for agent-a
17:    raise NotImplementedError
ok
NotImplementedError
# ./check prints ok because no test calls evict(); calling it raises NotImplementedError
```

**quilt**

```console
$ git quilt run agent-a --from plan --merge -- …
git quilt: 'agent-a' was to fill the patch cache-evict (src/cache.py::evict) and its marker is still there, so it is not filled. Replace the stand-in body and delete the `quilt:patch ...` line, or release it with `git quilt unlock --for agent-a` if it is no longer wanted.
$ git quilt merge agent-a   # after the agent really fills it
Merged 'agent-a' into plan as c0af5436. No tests needed: 'plan' is checked when it merges into the main line.
$ git quilt merge plan
Merged 'plan' into main as 0f9d228a. Tests passed first (`./check`): it changes evict().
```

*What to do:* Replace the stand-in body and delete the marker line, then merge again.

### 4. An agent renames or moves the function that holds a patch

Agent C moves `put()`'s body into `src/store.py` as `store_put()` while agent A, started earlier, fills it where it was.

**git worktree**

```console
$ git grep -n quilt:patch
src/store.py:2:    # quilt:patch cache-put-ttl for agent-a
$ git merge agent-a
CONFLICT (content): Merge conflict in src/cache.py
```

**quilt**

```console
$ git quilt status
       patch   cache-put-ttl  src/store.py::store_put, for agent-a
$ git quilt merge agent-a
git quilt: 'agent-a' and plan both changed: src/cache.py.
$ git quilt merge agent-a   # after it updates and fills the patch in store.py
Merged 'agent-a' into plan as 54258564. No tests needed: 'plan' is checked when it merges into the main line.
$ git quilt merge plan
Merged 'plan' into main as 49e681dd. No tests needed: no signature changed.
```

*What to do:* The marker moved with the function, so the patch is still found and still assigned. An agent that filled the old place conflicts exactly as in Git and updates its branch. Mark a patch with its `quilt:patch` comment, not `git quilt assign --for` on its name: a pure rename of an assigned name is refused (`src/cache.py::put is assigned to 'agent-a', so this branch cannot merge with that change`).

### 20. A file is assigned to one agent and a function in it to another

A person assigns `src/cache.py` to agent A and `src/cache.py::evict` to agent B.

**git worktree**

```console
# nothing to assign: both branches start, and Git merges them if they do not touch the same lines
```

**quilt**

```console
$ git quilt assign --for agent-b src/cache.py::evict   # the file was assigned first
git quilt: src/cache.py::evict (inside src/cache.py) is assigned to 'agent-a'. Choose another function or file, or see that branch's version with `git show agent-a:src/cache.py`.
$ git quilt assign --for agent-b src/cache.py::evict   # the function was assigned first
Assigned src/cache.py::evict to agent-b.
$ git quilt assign --for agent-a src/cache.py
Assigned src/cache.py to agent-a.
$ git quilt locks
  src/cache.py  for agent-a, 0 s
  src/cache.py::evict  for agent-b, 0 s
```

*What to do:* Assign the file first, or only assign functions. Assigned in the other order, both hold overlapping work and quilt says nothing. A branch assigned a whole file is also refused at merge with `has not changed it` even after editing it (see the list at the end of this page's report).

### 22. An agent edits a file a person has locked

A person wants the tests left alone. The agent changes `get()` and adds a test line to suit.

**git worktree**

```console
$ git merge agent-a
 tests/test_cache.py | 1 +
 2 files changed, 2 insertions(+), 1 deletion(-)
```

**quilt**

```console
$ git quilt lock tests/
Locked tests/ for someone.
$ git quilt run agent-a -- …
git quilt: tests/test_cache.py is locked by someone, so this branch cannot merge with that change. Undo it, or ask for `git quilt unlock tests`.
$ git quilt merge agent-a
git quilt: tests/test_cache.py is locked by someone, so this branch cannot merge with that change. Undo it, or ask for `git quilt unlock tests`.
```

*What to do:* Undo the change to `tests/`, or release the lock with `git quilt unlock tests`. A lock does not stop the edit, only the merge.

## Signatures

### 5. An agent changes a signature that another agent's branch calls

Agent A makes `default` keyword-only in `get()`. Agent B, working at the same time, adds `report.py`, which calls `cache.get(k, 0)`.

**git worktree**

```console
$ git merge agent-a
Fast-forward
$ git merge agent-b
Merge made by the 'ort' strategy.
$ ./check
TypeError: get() takes 1 positional argument but 2 were given
```

**quilt**

```console
$ git quilt merge agent-a
Merged 'agent-a' into main as ef9ba41c. Tests passed first (`./check`): it changes get().
$ git quilt merge agent-b
git quilt: 'agent-b' merges cleanly, and the check `./check` then fails, so nothing was merged.
TypeError: get() takes 1 positional argument but 2 were given
Fix it on the branch: bring it up to date with `git quilt run agent-b -- git merge main`, run the check there, and merge again.
$ git quilt merge agent-b   # after it updates and fixes the call
Merged 'agent-b' into main as 0e079823. Tests passed first (`./check`): get() changed on main since it began.
```

*What to do:* Agent B runs `git quilt run agent-b -- git merge main`, fixes the call, and merges again.

### 6. The main line's signature changed after a branch began

A person commits the same `get()` change straight to the main line while agent B is still writing a caller of the old form.

**git worktree**

```console
$ git merge agent-b
Merge made by the 'ort' strategy.
$ ./check
TypeError: get() takes 1 positional argument but 2 were given
```

**quilt**

```console
$ git quilt status
└─ agent-b  1 edit, 2 files, idle 1 s, 1 behind, overlay view
$ git quilt merge agent-b
git quilt: 'agent-b' merges cleanly, and the check `./check` then fails, so nothing was merged.
TypeError: get() takes 1 positional argument but 2 were given
Fix it on the branch: bring it up to date with `git quilt run agent-b -- git merge main`, run the check there, and merge again.
```

*What to do:* As in 5: update the branch, fix the caller, merge again.

## Shared files

### 7a. Every agent adds a changelog line; two add a dependency line

Three agents append to `CHANGES.md`, two of them also append to `requirements.txt`, each at the end of the file.

**git worktree**

```console
$ git merge agent-b   # after agent-a
CONFLICT (content): Merge conflict in CHANGES.md
CONFLICT (content): Merge conflict in requirements.txt
$ git merge agent-c   # on its own
CONFLICT (content): Merge conflict in CHANGES.md
```

**quilt**

```console
$ git quilt status
overlaps
  ~ CHANGES.md::<top>  agent-a, agent-b, agent-c  entries commute
  ~ requirements.txt::<top>  agent-a, agent-b  entries commute
$ git quilt merge agent-a; git quilt merge agent-b; git quilt merge agent-c
Merged 'agent-c' into main as 91130257. No tests needed: no signature changed.
$ cat CHANGES.md requirements.txt
- cache: keep a ttl with each entry
- cache: evict returns nothing for a missing key
- cache: document the module
pytest==8.2.0
orjson==3.10.3
redis==5.0.1
```

*What to do:* Nothing. A list file merges as the union of both sides.

### 7b. Two agents add an import to one file

Both put a new line above `import time`. Only a whole list file merges as a set; the top of a code file does not.

**git worktree**

```console
$ git merge agent-e   # after agent-d
CONFLICT (content): Merge conflict in src/cache.py
Automatic merge failed; fix conflicts and then commit the result.
```

**quilt**

```console
$ git quilt run agent-e -- …
git quilt: src/cache.py::<top> is also changed by 'agent-d'. The first to merge wins, and the other updates its branch with `git merge` inside its view.
$ git quilt merge agent-e
git quilt: 'agent-e' and main both changed: src/cache.py.
Bring the branch up to date with `git quilt run agent-e -- git merge main`, settle the conflicts there as in any Git merge and commit, then merge again.
```

*What to do:* The second agent updates its branch and settles the import block by hand, as in Git.

### 23. Two agents add a new function at the end of one file

Both append a function after `evict()`. Git sees two additions at one place.

**git worktree**

```console
$ git merge agent-a; git merge agent-b
CONFLICT (content): Merge conflict in src/cache.py
```

**quilt**

```console
$ git quilt status
overlaps
  ~ src/cache.py::<top>  agent-a, agent-b  entries commute
$ git quilt merge agent-b
git quilt: 'agent-b' and main both changed: src/cache.py.
Bring the branch up to date with `git quilt run agent-b -- git merge main`, settle the conflicts there as in any Git merge and commit, then merge again.
```

*What to do:* As in Git: update the second branch and keep both functions. The `~ entries commute` line is wrong for code, and the merge does conflict.

### 8. Two agents change a lockfile

Each adds a package to `requirements.txt` and to `uv.lock`. A lockfile is generated, so a person merging two versions is guessing.

**git worktree**

```console
$ git merge agent-b   # after agent-a
CONFLICT (content): Merge conflict in requirements.txt
CONFLICT (content): Merge conflict in uv.lock
```

**quilt**

```console
$ git quilt status
overlaps
  ~ requirements.txt::<top>  agent-a, agent-b  entries commute
  ~ uv.lock  agent-a, agent-b  regenerated, not merged
$ git quilt merge agent-b
git quilt: 'agent-b' and main both changed: uv.lock.
Bring the branch up to date with `git quilt run agent-b -- git merge main`, settle the conflicts there as in any Git merge and commit, then merge again.
```

*What to do:* Take either side of `uv.lock` and run the package manager's lock command. quilt does not regenerate it, and its message says to settle it as a text merge, which is the wrong advice for a lockfile.

### 9. Two agents create the same new file

Both write `src/ratelimit.py`, each with its own `allow()`.

**git worktree**

```console
$ git merge agent-b   # after agent-a
CONFLICT (add/add): Merge conflict in src/ratelimit.py
```

**quilt**

```console
$ git quilt run agent-b -- …
git quilt: src/ratelimit.py::allow is also changed by 'agent-a'. The first to merge wins, and the other updates its branch with `git merge` inside its view.
$ git quilt status
overlaps
  ! src/ratelimit.py::allow  agent-a, agent-b  collide
$ git quilt merge agent-b
git quilt: 'agent-b' and main both changed: src/ratelimit.py.
Bring the branch up to date with `git quilt run agent-b -- git merge main`, settle the conflicts there as in any Git merge and commit, then merge again.
```

*What to do:* Keep one `allow()`, or assign `src/ratelimit.py` to one agent before they start.

### 10. One agent deletes or renames a file another is editing

Agent A removes `src/legacy.py` while agent B edits it. Separately, agent C renames `src/keys.py` while agent D edits it.

**git worktree**

```console
$ git merge agent-b   # after the delete
CONFLICT (modify/delete): src/legacy.py deleted in HEAD and modified in agent-b.  Version agent-b of src/legacy.py left in tree.
$ git merge agent-d   # after the rename
Merge made by the 'ort' strategy.
$ cat src/cache_keys.py
MAX_PARTS = 8
    return ":".join(parts[:MAX_PARTS])
```

**quilt**

```console
$ git quilt merge agent-b   # after the delete
git quilt: 'agent-b' and main both changed: src/legacy.py.
Bring the branch up to date with `git quilt run agent-b -- git merge main`, settle the conflicts there as in any Git merge and commit, then merge again.
$ git quilt status   # the rename
overlaps
  ! src/keys.py::<top>  agent-c, agent-d  collide
$ git quilt merge agent-d   # after the rename
Merged 'agent-d' into main as 723eb015. Tests passed first (`./check`): make_key() changed on main since it began.
$ cat src/cache_keys.py
MAX_PARTS = 8
    return ":".join(parts[:MAX_PARTS])
```

*What to do:* For a delete, decide whether the file is wanted and settle it in the editing agent's view. A rename needs nothing, though `status` marks it as a collision.

### 15. One agent runs a formatter over files others are editing

Agent A re-indents `src/cache.py` to two spaces. Agents B and C edit single lines in it.

**git worktree**

```console
$ git merge agent-b   # after agent-a
CONFLICT (content): Merge conflict in src/cache.py
$ git merge agent-c   # on its own
CONFLICT (content): Merge conflict in src/cache.py
```

**quilt**

```console
$ git quilt status
overlaps
  ! src/cache.py::evict  agent-a, agent-c  collide
  ! src/cache.py::put  agent-a, agent-b  collide
$ git quilt merge agent-a
Merged 'agent-a' into main as e02a211a. Tests passed first (`./check`): it changes evict(), get(), put().
$ git quilt merge agent-b
git quilt: 'agent-b' and main both changed: src/cache.py.
```

*What to do:* Run the formatter alone, on a quiet main line, and merge it first. quilt does not treat a format-only change differently: every function it re-indents counts as changed, as the checks it ran on the formatter's own merge show.

### 16. Two agents change the same binary file

Both replace `assets/logo.png`.

**git worktree**

```console
$ git merge agent-b   # after agent-a
warning: Cannot merge binary files: assets/logo.png (HEAD vs. agent-b)
CONFLICT (content): Merge conflict in assets/logo.png
```

**quilt**

```console
$ git quilt run agent-b -- …
git quilt: assets/logo.png is also changed by 'agent-a'. The first to merge wins, and the other updates its branch with `git merge` inside its view.
$ git quilt status
overlaps
  ! assets/logo.png  agent-a, agent-b  collide
$ git quilt merge agent-b
git quilt: 'agent-b' and main both changed: assets/logo.png.
```

*What to do:* Choose one image (`git checkout --theirs assets/logo.png` in the second agent's view) and commit.

## Failures and clean-up

### 11. An agent is killed mid-work with uncommitted edits

The agent has edited two files and is killed with `kill -9`.

**git worktree**

```console
$ git status -sb   # in the worktree
## agent-a
 M CHANGES.md
 M src/cache.py
$ git branch -v
+ agent-a 67fed83 seed   # no commit: the edits are only files in the worktree
```

**quilt**

```console
# the command is killed
$ git log --oneline -1 agent-a
45a2029 Save work from the view
# git quilt itself is killed as well
$ git log --oneline -1 agent-b
b68e59a seed
$ git quilt status   # sees the edits still in the view
└─ agent-b  1 edit, 2 files, idle 0 s, overlay view
$ git quilt run agent-b -- true
$ git log --oneline -1 agent-b
d4e4449 Save work from the view
```

*What to do:* Nothing, for a killed command. If `git quilt` itself was killed, run any command on the branch (`git quilt run agent-b -- true`) and the files left in the view are saved.

### 12. An agent abandons its branch

Agent A commits some work, leaves a scratch file and never comes back. Something is left behind in both set-ups.

**git worktree**

```console
$ git worktree list; git branch -v
.../wt-agent-a  8427480 [agent-a]
+ agent-a 8427480 put: ttl (half done)
# the directory is deleted by hand; the uncommitted notes.tmp goes with it
$ git worktree prune; git worktree list
  agent-a 8427480 put: ttl (half done)
* main    f761808 seed
```

**quilt**

```console
$ git quilt status; git quilt locks; git branch -v
└─ agent-a  1 edit, 2 files, idle 0 s, overlay view
       list    notes.tmp::<top>
  src/cache.py::put  for agent-a, 1 s
+ agent-a cdd9bf7 Save work from the view
# 4 s idle, with the assignment limit set to 3 s (it is 8 hours)
$ git quilt merge agent-b   # wants the same function
git quilt: src/cache.py::put is assigned to 'agent-a', so this branch cannot merge with that change. Undo it, or ask for `git quilt unlock src/cache.py::put`.
$ git quilt assign --for agent-b src/cache.py::put
Assigned src/cache.py::put to agent-b.
$ git quilt merge agent-b
Merged 'agent-b' into main as 123903a6. No tests needed: no signature changed.
$ git quilt clean agent-a; git branch -D agent-a; git quilt locks
no locks
```

*What to do:* Delete the view with `git quilt clean agent-a` and the assignment with `git quilt unlock --for agent-a`. The work stays on the branch, scratch file included, because everything the command wrote was saved. An assignment lapses after eight idle hours, but only when another branch is assigned the same function; until then it still refuses the other branch's merge, and `git quilt locks` does not show it as lapsed.

### 17. An agent runs git itself inside its view

The agent commits with its own message, makes a spare branch, pushes, and tries to switch to `main`.

**git worktree**

```console
$ git commit; git branch spare; git push; git merge main; git branch -v
Already up to date.
* agent-a d66033f put: keep the ttl
  spare   d66033f put: keep the ttl
$ git switch main
fatal: 'main' is already used by worktree at '.../git'
```

**quilt**

```console
$ git quilt run agent-a -- sh -c 'git commit; git branch spare; git push; …'
Already up to date.
* agent-a b79eb2c put: keep the ttl
  spare   b79eb2c put: keep the ttl
git quilt: src/cache.py::put is also changed by 'spare'. The first to merge wins, and the other updates its branch with `git merge` inside its view.
$ git ls-remote origin
b79eb2ce05299599bbc51d9b7f5592a6e7f617ed	refs/heads/agent-a
$ git switch main
fatal: 'main' is already used by worktree at '/tmp/quilt-git-ggqou671'
$ git quilt status
overlaps
  ! src/cache.py::put  agent-a, other, spare  collide
```

*What to do:* Nothing is lost: the commit, the push and the branch are ordinary Git. A branch an agent makes for itself is counted as another agent in `status`: `spare`, and `other` from a later `git checkout -b other` in the same view, both show as colliding with `agent-a`. Delete them when done (`git branch -D spare`).

### 18. A person edits the main checkout while agents work

A person has an uncommitted line in `CHANGES.md`, which the agent's branch also changes. The merge is then made.

**git worktree**

```console
$ git merge agent-a
error: Your local changes to the following files would be overwritten by merge:
	CHANGES.md
Please commit your changes or stash them before you merge.
```

**quilt**

```console
$ git quilt merge agent-a
Merged 'agent-a' into main as 4ff8b512. No tests needed: no signature changed.
The files in .../quilt2 could not be updated because some have local changes. See them with `git status` there.
$ git status -sb
## main
MM CHANGES.md
M  src/cache.py
?? NOTES.txt
# when the person's edit is only to NOTES.txt, the same merge is clean:
$ git quilt merge agent-a
Merged 'agent-a' into main as 0c4148e3. No tests needed: no signature changed.
```

*What to do:* Stash or commit edits in the main checkout before a merge, as with `git merge` (`git stash`, merge, `git stash pop`, which then shows the conflict as Git would). After the message above, `git status` shows staged changes the merge did not make (`M  src/cache.py`); do not commit in the main checkout until they are settled.

### 19. A plan stops part-way

A plan fills three patches. One fill's command exits non-zero (the model's API refused it) after editing.

**git worktree**

```console
$ git branch -v   # after three agent scripts, one failed
+ fill-allow 2dd35aa fill allow
+ fill-count 6b4557b fill count
+ fill-reset 6e120ce plan: limits.py
  main       c9a4d91 seed
* plan       6e120ce plan: limits.py
$ git status -sb   # in the failed agent's worktree
 M src/limits.py
```

**quilt**

```console
$ git quilt plan plan.toml
  start  took    step      branch
x   0.6s   0.5s  fill      fill-reset
                           agent: tool call failed: rate limit from the model API
    0.6s   0.5s  fill      fill-allow
    0.6s   0.6s  fill      fill-count
1 step(s) did not succeed. Each says what to do. Fix, then run it again.
$ git quilt locks
  patch:limits.reset  for fill-reset, 1 s
  patch:limits.count  for fill-count, 1 s
  patch:limits.allow  for fill-allow, 1 s
```

*What to do:* Whether a fill that finished before the failure has merged depends on timing: in this run none had, and all three assignments stay; in an earlier run one had. Resume by hand: merge each good fill, then the plan. The failed step shows the command's last line and no next step. Running `git quilt plan` again runs every fill's command again, including the ones that finished, so a fill must cope with being run twice. Resuming a plan is not built.

## Environment

### 13. One agent installs a dependency in its view

Agent A installs `ratelimit_lib` into `vendor/` (which stands for `.venv` or `node_modules`; Git ignores it) and adds it to `requirements.txt`. The stand-in install here is a copy of a small package.

**git worktree**

```console
$ ls vendor   # agent B's worktree: ignored files are not checked out
ls: cannot access 'vendor': No such file or directory
# agent A copies vendor/ in, adds ratelimit_lib, and its test passes: ok 1
$ git merge agent-a; ls vendor; python3 tests/test_limits.py   # main checkout
orjson
ModuleNotFoundError: No module named 'ratelimit_lib'
```

**quilt**

```console
$ git quilt run agent-a -- sh -c 'install ratelimit_lib; ls vendor; python3 tests/test_limits.py'
orjson
ratelimit_lib
ok 1
$ git quilt run agent-b -- ls vendor
orjson
$ git quilt merge agent-a --always
git quilt: 'agent-a' merges cleanly, and the check `./check` then fails, so nothing was merged.
ModuleNotFoundError: No module named 'ratelimit_lib'
Fix it on the branch: bring it up to date with `git quilt run agent-a -- git merge main`, run the check there, and merge again.
$ git quilt merge agent-a
Merged 'agent-a' into main as 53c7348e. No tests needed: no signature changed.
$ ls vendor; python3 tests/test_limits.py   # main checkout
orjson
ModuleNotFoundError: No module named 'ratelimit_lib'
```

*What to do:* Install in the main checkout as well, after the merge, and in each branch that needs it. A view shares what is installed in the main checkout and keeps what it installs for itself; the manifest line merges, the installed files do not. With `--always`, the check runs in a fresh view of the result, where the install is not, so it fails, and the advice printed (merge main, run the check there) does not say to install. Without it no check runs, because no signature changed.

### 14. Agents' test runs need the same port or the same database file

Two agents run the tests at once. The tests write a relative `test.db` and an absolute `/tmp/…shared.db`, then listen on port 8765.

**git worktree**

```console
# two agents at once, each in its own worktree: python3 tests/test_server.py
rows in test.db: 1 | rows in /tmp/quilt-scen14-shared.db: 2
listening on port 8765
rows in test.db: 1 | rows in /tmp/quilt-scen14-shared.db: 2
cannot listen on port 8765: [Errno 98] Address already in use
```

**quilt**

```console
# two agents at once, each in its own view: git quilt run … -- python3 tests/test_server.py
rows in test.db: 1 | rows in /tmp/quilt-scen14-shared.db: 2
listening on port 8765
rows in test.db: 1 | rows in /tmp/quilt-scen14-shared.db: 2
cannot listen on port 8765: [Errno 98] Address already in use
```

*What to do:* Read the port and any shared path from an environment variable in the tests, and give each agent its own. A relative `test.db` is private in both set-ups, and the port and an absolute path are shared in both. A view has no network of its own.

### 21. Disk and set-up time for N agents on a repository with dependencies

Four agents on a repository with 30 MB of ignored, installed packages (300 files). A worktree has none of them and must install; the copy here stands in for that.

**git worktree**

```console
# four worktrees, each given a copy of vendor/ (a stand-in for installing)
set-up for four: 0.30 s
disk added: 120 MB
```

**quilt**

```console
# four views, each running one command and saving it
git quilt: overlay view made in 0.047 s sees 300 files in vendor/
git quilt: overlay view made in 0.034 s sees 300 files in vendor/
git quilt: overlay view made in 0.062 s sees 300 files in vendor/
git quilt: overlay view made in 0.066 s sees 300 files in vendor/
four views, with a command and a save in each: 2.78 s
disk added by the views' own files: 1 MB
```

*What to do:* On larger repositories, from [status](status.md), not run again here: four workspaces on ripgrep took 33.2 s and 1,616 MB as worktrees and 0.3 s and 1 MB as views; on vite, 4.5 s and 1,072 MB against 0.9 s and 1 MB. The worktree figure covers `git worktree add` and the copy only. The quilt figure includes running a command and saving it in each view; the view itself took about 0.04 s. The 1 MB is `du` of the views' own files, and the filesystem's used space moves by about 6 MB for each overlay view.
