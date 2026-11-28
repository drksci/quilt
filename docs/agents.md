# quilt for an agent

This page is written for a coding agent that has been told to use quilt. A person can point an agent at it with one line:

> Use quilt for parallel development: https://github.com/drksci/quilt/blob/main/docs/agents.md

quilt lets several agents work on one repository at once without a worktree each. Each agent works on its own branch, in a private view of the repository that sits at the repository's own path and already has the installed dependencies. Other agents do not see your half-finished work and you do not see theirs.

It is a prototype. [status.md](status.md) lists what exists and what is unverified.

## Run it without installing

quilt needs Git and [uv](https://docs.astral.sh/uv/). Nothing is added to the repository or to your configuration.

```bash
uvx --from git+https://github.com/drksci/quilt git-quilt brief
```

`brief` prints a briefing fitted to this repository: what rule files, tools and check commands it already has, and how to work. Read it and keep following the process the repository already has. Every command below can be run the same way, with `uvx --from git+https://github.com/drksci/quilt git-quilt` in place of `git quilt`.

## If you were started inside a view

Check with `echo $QUILT_BRANCH`. If it names a branch, you are in that branch's view.

- Work exactly as you normally would: edit files, run the tests, use `git`.
- Stay on your branch. Do not switch branches.
- When you stop, anything you have not committed is committed to the branch for you.
- You do not merge your own branch. Whoever started you does that.

## If you were not

A process cannot be moved into a view after it has started, so do not edit the checkout with your own file tools. Pick a short branch name, such as `fix-login`, and do each step through a command.

1. Look at what is in flight.

```bash
git quilt status
```

2. Change a file by running a command on your branch. The branch is made if it is new.

```bash
git quilt run fix-login -- sh -c 'cat > src/app.py' < /tmp/app.py
```

3. Run the tests there, with the repository's installed dependencies.

```bash
git quilt run fix-login -- pytest -q
```

4. Review the work with ordinary Git. Your branch is an ordinary branch.

```bash
git diff main...fix-login
```

5. Merge it. The merge is made on the current main line. If your branch changes a signature, the repository's check is run on the result first.

```bash
git quilt merge fix-login
```

To start another agent on a branch of its own, start its process inside the view: `git quilt run other-branch -- AGENT`.

## When something is in the way

Nothing you write is ever refused. Problems are reported when a command ends and when you merge, and each message says what to do.

- **Another branch changes the same function.** The first to merge wins. If yours is second, run `git quilt run fix-login -- git merge main`, settle the conflict as in any Git merge, commit, and merge again.
- **You changed something a person locked.** That file is not yours to change, such as a specification or a test. Undo the change, and say what you wanted changed.
- **The check fails.** It runs only when your branch changes a signature. Nothing was merged. Bring your branch up to date with the main line, fix it there, and merge again.

## Reading status

```text
main  49943b5a
├─ blog  2 edits, 2 files, idle 1 s
│    ~ list    CHANGES.rst::<top>
│    ! code    examples/tutorial/flaskr/blog.py::index
└─ nav  3 edits, 3 files, idle 0 s, overlay view
     ~ list    CHANGES.rst::<top>
     ! code    examples/tutorial/flaskr/blog.py::index
       list    src/flask/app.py::<top>

overlaps
  ~ CHANGES.rst::<top>  blog, nav  entries commute
  ! examples/tutorial/flaskr/blog.py::index  blog, nav  collide
```

- `!` marks a surface that another branch also changes and where the two changes collide.
- `~` marks a shared surface where both changes can stand: entries added to a list, or a derived file that will be regenerated.
- `holes` lists the functions reserved for a branch, and `locked by a person` lists what no branch may change.
- `git quilt status --json` gives the same as data.

## Splitting work between agents: holes and plugs

A function's signature is a contract and its body is a hole. To hand pieces of one change to several agents:

1. On one branch, add every new function with its final signature and a stand-in body that the language accepts, such as raising "not implemented" or returning a fixed value. Merge that branch. Adding functions breaks nobody, so it merges without a check.
2. Reserve each function for the branch that will fill it. The locks are taken all together or not at all.

```bash
git quilt lock --task login-form src/forms.py::LoginForm src/views.py::login
```

3. Start one agent per branch. Each replaces its stand-ins with real bodies and leaves the signatures alone. Such a branch merges at once, without a check, and cannot collide with another.
4. If a signature turns out to be wrong, change it on its own branch. That merge runs the repository's check, because it is the one kind of change that can break other branches.

`git quilt status` lists each hole as not declared yet, open, or being filled. There is no need to write tests first.

## As tools

Where a harness speaks the Model Context Protocol, `git quilt mcp` serves the same functions as tools over stdio: `quilt_brief`, `quilt_status`, `quilt_add`, `quilt_show`, `quilt_run`, `quilt_lock`, `quilt_merge` and `quilt_survey`. `quilt_add` writes a file's content to a branch without a shell. The command to start the server without installing is:

```bash
uvx --from git+https://github.com/drksci/quilt git-quilt mcp
```

It has been tested with hand-written requests and not yet with a real harness.
