# Scenarios

Each case below was run twice on a small throwaway repository, once with a `git worktree` per agent and once with quilt, and the output shown is copied from those runs. Where quilt does not help, the table says so.

| # | Scenario | git worktree | quilt | State |
|---|---|---|---|---|
| 1 | Two agents fill the same patch | Conflict at the second merge | Shown in `status` while they work; the second updates, then merges | flagged |
| 2 | An agent removes another agent's patch | Merges; the marker is gone | Warned when the run ends; merge refused, naming the patch | handled |
| 3 | An agent says done and leaves the stand-in | Merges; the stand-in ships | Merge refused until the patch is filled | handled |
| 4 | The function holding a patch is renamed or moved | A comment in a file; an early fill conflicts | Patch found at its new place; a function assigned by name follows a pure rename; an early fill conflicts as in Git | handled |
| 5 | A signature changes under another branch's caller | Both merge; the main line fails | Checks run first; the second merge is refused | handled |
| 6 | The main line's signature changed after a branch began | Merges; the main line fails | Same refusal; update, fix, merge | handled |
| 7a | Every agent adds a changelog line; two add a dependency | Conflict in each file | Union of both sides | handled |
| 7b | Two agents add an import to one file | Conflict | Conflict, shown early in `status` | flagged |
| 8 | Two agents change a lockfile | Conflict | Conflict; the message says to regenerate the lockfile and names it | flagged |
| 9 | Two agents create the same new file | add/add conflict | Shown early; merge refused with a next step | flagged |
| 10 | One agent deletes or renames a file another edits | Delete conflicts; a rename is followed | Same results; `status` says the rename merges | flagged |
| 11 | An agent is killed mid-work | Edits stay as files in the worktree, uncommitted | Saved to the branch; saved by the next command if `git quilt` died too | handled |
| 12 | An agent abandons its branch | A directory and a branch stay | A view, a branch and an assignment stay; `locks` marks it lapsed and a fresh `assign` takes it over | flagged |
| 13 | An agent installs a dependency in its view | Each worktree installs its own | Others and the main checkout do not see it; the merge check says to install it in the main checkout | flagged |
| 14a | Tests need the same port | Shared port collides | `git quilt alone` gives each test run a private `localhost` | handled |
| 14b | Tests need the same file outside the repository | Shared path collides | Same | same as Git |
| 15 | An agent runs a formatter over others' files | Conflicts | Shown early; conflicts, and no format-only rule | not handled |
| 16 | Two agents change the same binary file | Binary conflict | Shown early; merge refused with a next step | flagged |
| 17 | An agent runs git itself in its view | Works; `main` is refused | Works; `main` is refused; its own branches are not counted as agents | same as Git |
| 18 | A person edits the main checkout, then a merge is made | Merge refused before it starts | Merge refused before it starts, with the next step, when the edit touches what it changes | handled |
| 19 | A plan stops part-way | No plan; a script of your own | Stops naming the step and the command to resume; a re-run skips fills already merged | handled |
| 20 | A file and a function in it are assigned to different agents | Nothing to assign | Refused in either order, with the next step | handled |
| 21 | Disk and set-up time for N agents | A copy and an install each | 1 MB and 0.3 s for four on ripgrep, against 1,616 MB and 33.2 s | handled |
| 22 | An agent edits a file a person locked | Nothing stops it | Merge refused | handled |
| 23 | Two agents add a function at the end of one file | Conflict | Conflict, shown early in `status` | flagged |

State says who has to act:

- **handled**: quilt prevents the problem, or refuses the merge and says what to do.
- **flagged**: quilt tells the agent or a person, who then settles it as in Git.
- **same as Git**: quilt neither helps nor gets in the way.
- **not handled**: a gap; the problem stays, or the advice quilt gives does not fit.

The quilt output is from commit `d9ad84f`, the build that becomes version 0.1.1; hashes and timings differ on every run.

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
git quilt: 'agent-b' removed the patch cache-put-ttl (src/cache.py::put), which belongs to 'agent-a'. Put its `quilt:patch cache-put-ttl` line back, or ask whoever started the plan to release it with `git quilt unlock --for agent-a`.
git quilt: src/cache.py::put is also changed by 'agent-a'. The first to merge wins, and the other updates its branch with `git merge` inside its view.
$ git quilt status
overlaps
  ! src/cache.py::put  agent-a, agent-b  collide
$ git quilt merge agent-b
git quilt: 'agent-b' and plan both changed: src/cache.py.
Bring the branch up to date with `git quilt run agent-b -- git merge plan`, settle the conflicts there as in any Git merge and commit, then merge again.
```

*What to do:* Settle it in the second agent's view, as in any Git merge (`git quilt run agent-b -- git merge plan`), then merge again. To prevent it, assign the patch to one agent with `git quilt assign --for agent-a src/cache.py::put`; the first message above is that assignment warning agent B, and the last is the overlap warning.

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
$ git quilt run agent-b --from plan -- …
git quilt: 'agent-b' removed the patch cache-put-ttl (src/cache.py::put), which belongs to 'agent-a'. Put its `quilt:patch cache-put-ttl` line back, or ask whoever started the plan to release it with `git quilt unlock --for agent-a`.
$ git quilt merge agent-b
git quilt: 'agent-b' removed the patch cache-put-ttl (src/cache.py::put), which belongs to 'agent-a'. Put its `quilt:patch cache-put-ttl` line back, or ask whoever started the plan to release it with `git quilt unlock --for agent-a`.
```

*What to do:* Put the `quilt:patch cache-put-ttl` line back, or release the patch with `git quilt unlock --for agent-a`. The run warns as it ends, and the merge refuses.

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
Merged 'agent-a' into plan as 92cdba58. No tests needed: 'plan' is checked when it merges into the main line.
$ git quilt merge plan
Merged 'plan' into main as 21184488. Tests passed first (`./check`): it changes evict().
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
Merged 'agent-a' into plan as 2234b9d2. No tests needed: 'plan' is checked when it merges into the main line.
$ git quilt merge plan
Merged 'plan' into main as c642c1a9. No tests needed: no signature changed.
# a function assigned by name, in a fresh repository
$ git quilt merge agent-d   # a pure rename of evict()
Merged 'agent-d' into main as 9dc37faa. Tests passed first (`./check`): it changes evict(). src/cache.py::evict is now src/cache.py::remove; its assignment to 'agent-a' follows it.
$ git quilt locks
  src/cache.py::remove  for agent-a, 0 s
$ git quilt merge agent-e   # a rename that also edits get()
git quilt: src/cache.py::get is assigned to 'agent-a', so this branch cannot merge with that change. Undo it, or ask for `git quilt unlock src/cache.py::get`.
```

*What to do:* The marker moved with the function, so the patch is still found and still assigned. An agent that filled the old place conflicts exactly as in Git and updates its branch. A function assigned by name (`git quilt assign --for`) has no marker. It follows a pure rename, where one function was removed and one added with exactly the same body: the merge goes through and the assignment moves to the new name. A rename that also edits the body is refused, since quilt cannot tell it from a different function; the agent undoes the edit, or asks for `git quilt unlock`.

### 20. A file is assigned to one agent and a function in it to another

A person assigns `src/cache.py` to agent A and `src/cache.py::evict` to agent B, in either order.

**git worktree**

```console
# nothing to assign: both branches start, and Git merges them if they do not touch the same lines
```

**quilt**

```console
$ git quilt assign --for agent-b src/cache.py::evict   # the file was assigned first
git quilt: src/cache.py::evict (inside src/cache.py) is assigned to 'agent-a'. Choose another function or file, or see that branch's version with `git show agent-a:src/cache.py`.
$ git quilt assign --for agent-a src/cache.py   # the function was assigned first
git quilt: src/cache.py cannot be assigned as a whole: src/cache.py::evict in it is assigned to 'agent-b'. Assign the other functions in it one at a time, or release it with `git quilt unlock src/cache.py::evict` and then assign src/cache.py.
$ git quilt locks
  src/cache.py::evict  for agent-b, 0 s
$ git quilt merge agent-a   # the whole file, after it edits put()
Merged 'agent-a' into main as 7587a958. No tests needed: no signature changed.
```

*What to do:* Both orders are refused, and the message names the assignment in the way and the `unlock` that frees it. Assign the file, or its functions one by one. A branch assigned a whole file has filled it when it changes anything in the file.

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
Merged 'agent-a' into main as 9da4bc40. Tests passed first (`./check`): it changes get().
$ git quilt merge agent-b
git quilt: 'agent-b' merges cleanly, and the check `./check` then fails, so nothing was merged.
TypeError: get() takes 1 positional argument but 2 were given
Fix it on the branch: bring it up to date with `git quilt run agent-b -- git merge main`, run the check there, and merge again.
$ git quilt merge agent-b   # after it updates and fixes the call
Merged 'agent-b' into main as 477cc46f. Tests passed first (`./check`): get() changed on main since it began.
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
└─ agent-b  1 edit, 2 files, idle 0 s, 1 behind, view: overlay, private ports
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
Merged 'agent-c' into main as c928a7db. No tests needed: no signature changed.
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
  ! src/cache.py::<top>  agent-a, agent-b  collide
$ git quilt merge agent-b
git quilt: 'agent-b' and main both changed: src/cache.py.
Bring the branch up to date with `git quilt run agent-b -- git merge main`, settle the conflicts there as in any Git merge and commit, then merge again. In src/cache.py each branch changed different functions, but on neighbouring lines, which Git reads as one change. A blank line between two stand-ins keeps their lines apart.
```

*What to do:* As in Git: update the second branch and keep both functions. `status` asks Git what the merge will do for the loose text of a code file, so it now says `collide`, and the merge conflicts as it said.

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
uv.lock is a generated file, so a merge cannot settle it. Bring the branch up to date with `git quilt run agent-b -- git merge main`, regenerate uv.lock there with the project's own tool (the one that wrote it), `git add` the result, commit, then merge again. requirements.txt is a list: quilt keeps both sides' lines, but `git merge` stops on it too, so keep every line from both sides there.
```

*What to do:* Do what the message says: update the branch, regenerate `uv.lock` there with the package manager's lock command, commit and merge again. quilt does not run the tool.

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
git quilt: src/ratelimit.py::<top> is also changed by 'agent-a'. The first to merge wins, and the other updates its branch with `git merge` inside its view.
git quilt: src/ratelimit.py::allow is also changed by 'agent-a'. The first to merge wins, and the other updates its branch with `git merge` inside its view.
$ git quilt status
overlaps
  ! src/ratelimit.py::<top>  agent-a, agent-b  collide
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
  ~ src/keys.py::<top>  agent-c, agent-d  merge follows the rename
$ git quilt merge agent-d   # after the rename
Merged 'agent-d' into main as f42448dd. Tests passed first (`./check`): make_key() changed on main since it began.
$ cat src/cache_keys.py
MAX_PARTS = 8
    return ":".join(parts[:MAX_PARTS])
```

*What to do:* For a delete, decide whether the file is wanted and settle it in the editing agent's view. A rename needs nothing: `status` asks Git, and says the merge follows it.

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
Merged 'agent-a' into main as 44fd8c4e. Tests passed first (`./check`): it changes evict(), get(), put(). Only the layout of a signature changed, and a signature is compared as text, so that counts as a change (no format rule is built).
$ git quilt merge agent-b
git quilt: 'agent-b' and main both changed: src/cache.py.
```

*What to do:* Run the formatter alone, on a quiet main line, and merge it first. quilt does not treat a format-only change differently: it compares each signature as text, so every function the formatter re-indents counts as changed, and the message after the check says so. A rule for formatting is not built.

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
+ agent-a 91aa2c1 seed   # no commit: the edits are only files in the worktree
```

**quilt**

```console
# the command is killed
$ git log --oneline -1 agent-a
83d57fe Save work from the view
# git quilt itself is killed as well
$ git log --oneline -1 agent-b
83dfc18 seed
$ git quilt status   # names the branch whose view holds the edits
  agent-b  nothing saved yet: a command is running in its view, or was cut off. `git quilt run agent-b -- true` saves what a cut-off command wrote.
$ git quilt run agent-b -- true
$ git log --oneline -1 agent-b
afa1bc9 Save work from the view
```

*What to do:* Nothing, for a killed command. If `git quilt` itself was killed, run any command on the branch (`git quilt run agent-b -- true`) and the files left in the view are saved.

### 12. An agent abandons its branch

Agent A commits some work, leaves a scratch file and never comes back. Something is left behind in both set-ups.

**git worktree**

```console
$ git worktree list; git branch -v
.../wt-agent-a  e17e6b9 [agent-a]
+ agent-a e17e6b9 put: ttl (half done)
# the directory is deleted by hand; the uncommitted notes.tmp goes with it
$ git worktree prune; git worktree list
  agent-a e17e6b9 put: ttl (half done)
* main    4c29349 seed
```

**quilt**

```console
$ git quilt status; git quilt locks; git branch -v
└─ agent-a  1 edit, 2 files, idle 0 s, view: overlay, private ports
       list    notes.tmp::<top>
  src/cache.py::put  for agent-a, 0 s
+ agent-a 1e71b5a Save work from the view
# 4 s idle, with the assignment limit set to 3 s (it is 8 hours)
$ git quilt locks
  src/cache.py::put  for agent-a, 4 s, lapsed: idle for over 3 s. `git quilt assign --for BRANCH src/cache.py::put` takes it over
$ git quilt merge agent-b   # wants the same function
git quilt: src/cache.py::put is assigned to 'agent-a', so this branch cannot merge with that change. The assignment has lapsed, as 'agent-a' has been idle for over 3 s: take it over with `git quilt assign --for agent-b src/cache.py::put`, or ask for `git quilt unlock src/cache.py::put`.
$ git quilt assign --for agent-b src/cache.py::put
Assigned src/cache.py::put to agent-b.
$ git quilt merge agent-b
Merged 'agent-b' into main as bbff6549. No tests needed: no signature changed.
$ git quilt clean agent-a; git branch -D agent-a; git quilt locks
no locks
```

*What to do:* Delete the view with `git quilt clean agent-a` and the assignment with `git quilt unlock --for agent-a`. The work stays on the branch, scratch file included, because everything the command wrote was saved. An assignment lapses after eight idle hours. `git quilt locks` then marks it, and the refusal says a fresh `assign` takes it over; until someone does, it still refuses the other branch's merge.

### 17. An agent runs git itself inside its view

The agent commits with its own message, makes a spare branch, pushes, and tries to switch to `main`.

**git worktree**

```console
$ git commit; git branch spare; git push; git merge main; git branch -v
Already up to date.
* agent-a c8bc77e put: keep the ttl
  spare   c8bc77e put: keep the ttl
$ git switch main
fatal: 'main' is already used by worktree at '.../git'
```

**quilt**

```console
$ git quilt run agent-a -- sh -c 'git commit; git branch spare; git push; …'
Already up to date.
* agent-a 8a99ebe put: keep the ttl
  spare   8a99ebe put: keep the ttl
$ git ls-remote origin
8a99ebec29aaedc50660123a230c505ca426f9f4	refs/heads/agent-a
$ git switch main
fatal: 'main' is already used by worktree at '/tmp/quilt-git-A1DV6b'
$ git quilt status
no two branches change the same file or function
```

*What to do:* Nothing is lost: the commit, the push and the branch are ordinary Git. A branch an agent makes for itself (`spare`, and `other` from a later `git checkout -b other` in the same view) points at or behind the agent's own branch, so `status` counts it as that agent's work and not as another agent. Delete them when done (`git branch -D spare`).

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
git quilt: 'agent-a' was not merged: .../quilt2 has local changes to CHANGES.md, which the merge also changes. Nothing was merged. In .../quilt2, commit them or put them aside with `git stash`, then run `git quilt merge agent-a` again. `git stash pop` brings put-aside changes back.
$ git status -sb; git diff HEAD --stat; git log --oneline -2
## main
 M CHANGES.md
?? NOTES.txt
# when the person's edit is only to NOTES.txt, the same merge goes through and the edit is kept:
$ git quilt merge agent-a
Merged 'agent-a' into main as fc9d4adb. No tests needed: no signature changed.
$ git status -sb
## main
?? NOTES.txt
```

*What to do:* Do what the message says: commit the edits, or put them aside with `git stash`, merge, and bring them back with `git stash pop`, which then shows any conflict as Git would. Edits to files the merge does not change do not stop it. When it refuses, nothing is merged and the checkout is as it was.

### 19. A plan stops part-way

A plan fills three patches. One fill's command exits non-zero (the model's API refused it) after editing. The other two have finished and merged by then.

**git worktree**

```console
$ git branch -v   # after three agent scripts, one failed
+ fill-allow 585259c fill allow
+ fill-count fd09413 fill count
+ fill-reset 21d1f37 plan: limits.py
  main       7d7bc14 seed
* plan       21d1f37 plan: limits.py
$ git status -sb   # in the failed agent's worktree
 M src/limits.py
```

**quilt**

```console
$ git quilt plan plan.toml
  start  took    step      branch
    0.2s   0.0s  assign    fill-allow
    0.2s   0.0s  assign    fill-reset
    0.2s   0.0s  assign    fill-count
    0.2s   0.1s  fill      fill-count
    0.2s   0.2s  fill      fill-allow
    0.4s   0.1s  merge     fill-count
                           Merged 'fill-count' into limits as 1086edf2. No tests needed: 'limits' is checked when it merges into the main line.
    0.5s   0.1s  merge     fill-allow
                           Merged 'fill-allow' into limits as c3a2cd20. No tests needed: 'limits' is checked when it merges into the main line.
x   0.2s   2.1s  fill      fill-reset
                           agent: tool call failed: rate limit from the model API
x   2.4s   0.0s  unmerged  fill-reset
                           its command failed (agent: tool call failed: rate limit from the model API). What it saved is on the branch 'fill-reset'
Stopped at the fill step for 'fill-reset'. To resume, fix what it says, then run `git quilt plan .../plan.toml` again.
NOT MERGED, so the plan is not done: 1 fill (fill-reset). Its work is still on its own branch, and the rows marked x above say why.
Fills already merged into 'limits' (fill-count, fill-allow) are not run again. The others run again on the branches they have, with what they saved.
# the cause is fixed; the same command is run again
$ git quilt plan plan.toml
  start  took    step      branch
    0.0s   0.0s  resume    limits
                           fill-allow, fill-count already merged into 'limits', so they are not run again.
    0.0s   0.0s  outline   limits
    0.0s   0.1s  check     limits
    0.1s   0.0s  assign    fill-reset
    0.1s   0.2s  fill      fill-reset
    0.3s   0.1s  merge     fill-reset
                           Merged 'fill-reset' into limits as 28f87276. No tests needed: no signature changed.
    0.4s   0.1s  merge     limits
                           Merged 'limits' into main as 6e283609. Tests passed first (`./check`): asked for.
Every step succeeded.
```

*What to do:* Fix the cause, then run the command the message gives. Fills already merged into the plan's branch are skipped and `declare` is not run again, so the merged work is not written over. The fill that failed runs again on the branch it has, with what it saved. A fill that had finished but not merged when the plan stopped is run again too, so a fill must cope with being run twice.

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
git quilt: 'agent-a' merges cleanly, and the check `./check` then could not run, so nothing was merged.
ModuleNotFoundError: No module named 'ratelimit_lib'
The output suggests a package that is not installed. The check runs in a fresh view of the merged result, which has the packages installed in .../quilt and not those the branch installed in its own view. If the branch added a dependency, install it there with the project's own install command, then merge again. Otherwise fix it on the branch: bring it up to date with `git quilt run agent-a -- git merge main`, run the check there, and merge again.
$ git quilt merge agent-a
Merged 'agent-a' into main as 64a2b2b1. No tests needed: no signature changed.
$ ls vendor; python3 tests/test_limits.py   # main checkout
orjson
ModuleNotFoundError: No module named 'ratelimit_lib'
```

*What to do:* Install in the main checkout as well, after the merge, and in each branch that needs it. A view shares what is installed in the main checkout and keeps what it installs for itself; the manifest line merges, the installed files do not. With `--always`, the check runs in a fresh view of the result, where the install is not, so it fails; the message now says that, and to install in the main checkout. Without `--always` no check runs, because no signature changed. Carrying the install over is not built: it needs an install step that quilt knows to run.

### 14. Agents' test runs need the same port or the same database file

Two agents run the tests at once. The tests write a relative `test.db` and an absolute `/tmp/…shared.db`, then listen on port 8765. In the quilt run each test command is given a private `localhost` by `git quilt alone` (see [usage](usage.md#run-tests-alone)); without it the second agent fails as in the worktree run.

**git worktree**

```console
# two agents at once, each in its own worktree: python3 tests/test_server.py
rows in test.db: 1 | rows in /tmp/quilt-scen14-shared.db: 2
cannot listen on port 8765: [Errno 98] Address already in use
rows in test.db: 1 | rows in /tmp/quilt-scen14-shared.db: 2
cannot listen on port 8765: [Errno 98] Address already in use
```

**quilt**

```console
# two agents at once, each in its own view: git quilt run … -- git quilt alone -- python3 tests/test_server.py
rows in test.db: 1 | rows in /tmp/quilt-scen14-shared.db: 2
listening on port 8765
rows in test.db: 1 | rows in /tmp/quilt-scen14-shared.db: 2
listening on port 8765
```

*What to do:* Run each test command as `git quilt alone -- COMMAND`, which also covers the merge check. A relative `test.db` is private in both set-ups. A path outside the repository, such as `/tmp/…shared.db`, is shared in both: read it from an environment variable in the tests and give each agent its own.

### 21. Disk and set-up time for N agents on a repository with dependencies

Four agents on a repository with 30 MB of ignored, installed packages (300 files). A worktree has none of them and must install; the copy here stands in for that.

**git worktree**

```console
# four worktrees, each given a copy of vendor/ (a stand-in for installing)
set-up for four: 0.13 s
disk added: 120 MB
```

**quilt**

```console
# four views, each running one command and saving it
git quilt: overlay view made in 0.014 s sees 300 files in vendor/
git quilt: overlay view made in 0.012 s sees 300 files in vendor/
git quilt: overlay view made in 0.010 s sees 300 files in vendor/
git quilt: overlay view made in 0.012 s sees 300 files in vendor/
four views, with a command and a save in each: 1.21 s
disk added by the views' own files: 1 MB
```

*What to do:* On larger repositories, from [status](status.md), not run again here: four workspaces on ripgrep took 33.2 s and 1,616 MB as worktrees and 0.3 s and 1 MB as views; on vite, 4.5 s and 1,072 MB against 0.9 s and 1 MB. The worktree figure covers `git worktree add` and the copy only. The quilt figure includes running a command and saving it in each view; the view itself took about 0.04 s. The 1 MB is `du` of the views' own files, and the filesystem's used space moves by about 6 MB for each overlay view.
