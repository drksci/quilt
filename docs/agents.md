# quilt for an agent

This page is written for a coding agent that has been told to use quilt. A person can point an agent at it with one line:

> Use quilt for parallel development: https://github.com/drksci/quilt/blob/main/docs/agents.md

quilt lets several agents work on one repository at once without a worktree each. Your edits are kept as commits on a ref named after your task. The checkout on disk is never changed, so other agents do not see your half-finished work and you do not see theirs.

Task refs, views, status and the tool server are a prototype. Claims and landing are not built: nothing stops two tasks editing the same function, and nothing merges a task for you. [status.md](status.md) lists what exists.

## Run it without installing

quilt needs Git and [uv](https://docs.astral.sh/uv/). Nothing is installed and nothing is added to the repository or to your configuration.

```bash
uvx --from git+https://github.com/drksci/quilt git-quilt init
```

`init` reports what it found and writes nothing: the kind of view this machine supports, the dependency directories views will share, and the check commands the repository declares. Every command below can be run the same way, with `uvx --from git+https://github.com/drksci/quilt git-quilt` in place of `git quilt`.

## Work in a task

Pick a short name for your task, such as `fix-login`. Use one task per agent.

1. Look at what is in flight before you start.

```bash
git quilt status
```

2. Write a file. The whole new content goes on stdin.

```bash
git quilt write fix-login src/app.py < /tmp/app.py
```

3. Read a file as your task sees it, with your edits over HEAD.

```bash
git quilt read fix-login src/app.py
```

4. Run the tests against your task's files, with the repository's installed dependencies.

```bash
git quilt run fix-login -- pytest -q
```

5. Check for overlaps before you report the work as finished.

```bash
git quilt status
```

Your work is the ref `refs/quilt/tasks/fix-login`. It can be diffed, pushed or turned into a branch with ordinary Git, for example `git branch fix-login refs/quilt/tasks/fix-login`.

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

- `!` marks a surface that another task also changes and where the two changes collide. Stop and tell the person, or the other agent, before going further.
- `~` marks a shared surface where both changes can stand: entries added to a list, or a derived file that will be regenerated.
- `git quilt status --json` gives the same as data.

## Rules that keep it working

- Edit files only through `git quilt write`, or inside `git quilt run`. Do not edit the checkout directly.
- A file changed by a command inside `git quilt run` (a formatter, a lockfile) stays in the view and does not reach your task. Write it with `git quilt write` if it has to be kept.
- Run one command at a time in a task.
- Do not switch branches in the main checkout.

## As tools

Where a harness speaks the Model Context Protocol, `git quilt mcp` serves the same commands as tools over stdio: `quilt_status`, `quilt_init`, `quilt_read`, `quilt_write`, `quilt_run` and `quilt_survey`. The command to start it without installing is:

```bash
uvx --from git+https://github.com/drksci/quilt git-quilt mcp
```

It has been tested with hand-written requests and not yet with a real harness.
