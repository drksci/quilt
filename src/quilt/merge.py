"""Merge a task into the main line: the commit of its transaction.

A task was written against a snapshot of the main line, which may have moved
since. The merge is made on the current head without touching any checkout,
checked in a fresh view, and then the branch is moved only if it still points
where it did. The first task to merge wins; a later one that truly conflicts
is told to bring itself up to date inside its own view with plain `git merge`.

The check is not a test-first gate. A branch that only fills bodies cannot
undo what another branch relies on, so it merges without one. The check is
run where a signature changes.

Git's own three-way merge is the coarse tier and settles most of it. On top
of that, a file that is a list of entries is merged as the union of both
sides. A derived file is not merged at all: it has to be regenerated.
"""

from __future__ import annotations

import os
import tempfile

from . import alone, locks, patches, ports, view
from . import status as statuses
from . import task as tasks
from .git import GitError, attempt, git, raw
from .survey import DERIVED, LIST, file_kind


class CheckFailed(GitError):
    """The branch merges cleanly and the check then fails on the result: nothing was merged."""


def merge(
    repo: str,
    task: str,
    check: str | None = None,
    checked: bool = True,
    always: bool = False,
    within: bool = False,
    shared: bool = False,
) -> str:
    """Merge a task and return what happened, as text for a person or an agent.

    `within` says that the branch it merges into is a plan's, whose outline already passed the
    check, so a fill that changes a signature is checked there too, not only at the end.
    The check runs alone, with a private localhost, unless `shared` asks for the network.
    """
    if os.environ.get(view.INSIDE):
        raise GitError(
            f"This is the view of '{os.environ[view.INSIDE]}', and a merge is made from "
            "outside it. Finish and leave; whoever started this session merges the branch."
        )
    main = str(view.main_checkout(repo))
    code, line = attempt(main, "symbolic-ref", "-q", "HEAD")
    into = tasks.parent(repo, task)
    if into is None and code != 0:
        raise GitError(
            "The main checkout is not on a branch, so there is nothing to merge into. "
            "Check out the branch that others should merge into, then run this again."
        )
    # A branch merges into the branch it was started from, and otherwise the main line.
    branch = tasks.REFS + into if into else line.strip()
    head, tip = git(repo, "rev-parse", branch).strip(), tasks.tip(repo, task)
    if tip is None:
        raise GitError(
            f"There is no branch '{task}'. See what is in flight with `git quilt status`."
        )
    # A function or file assigned to this branch that it has not changed is still open. A change
    # anywhere inside an assigned file or directory counts.
    changed = next((t.surfaces for t in statuses.status(repo, only=task).tasks), {})
    unfilled = sorted(
        lock.surface
        for lock, _ in locks.held(repo).values()
        if lock.by == locks.TASK
        and lock.holder == task
        and not any(lock.covers(surface) for surface in changed)
        and not lock.surface.startswith(patches.PATCH)
    )
    if unfilled:
        raise GitError(
            f"'{task}' was to fill {', '.join(unfilled)} and has not changed "
            f"{'it' if len(unfilled) == 1 else 'them'}. Fill what was assigned, or release it "
            f"with `git quilt unlock --for {task}` if it is no longer wanted."
        )
    if attempt(repo, "merge-base", "--is-ancestor", tip, head)[0] == 0:
        _finish(repo, task)
        return f"'{task}' was already in {_short(branch)}. Nothing to do."

    _patch_rules(repo, task, head, tip)
    open_ = sorted(
        f"{lock.surface} (for {lock.holder})"
        for lock, _ in locks.held(repo).values()
        if lock.by == locks.TASK
        and tasks.parent(repo, lock.holder) == task
        and not lock.surface.startswith(patches.PATCH)
    )
    if open_:
        raise GitError(
            f"'{task}' still has patches that are not filled: {', '.join(open_)}. Merge the "
            "branches that fill them first, or release each with `git quilt unlock --for BRANCH`."
        )
    mine = statuses.status(repo, only=task)
    said = statuses.concerns(repo, task, mine)
    blocked = [c for c in said if "cannot merge with that change" in c]
    if blocked:
        raise GitError("\n".join(blocked))
    renamed = statuses.followed(repo, task, mine)

    tree, unsettled, derived = _merged_tree(repo, head, tip)
    if unsettled:
        update = f"`git quilt run {task} -- git merge {_short(branch)}`"
        said = f"'{task}' and {_short(branch)} both changed: {', '.join(unsettled)}.\n"
        rest = [p for p in unsettled if p not in derived]
        if derived:
            names = ", ".join(derived)
            said += (
                f"{names} {_generated(derived)}, so a merge cannot settle "
                f"{'it' if len(derived) == 1 else 'them'}. Bring the branch up to date with "
                f"{update}, regenerate {names} there with the project's own tool (the one that "
                "wrote it), `git add` the result"
            )
            said += (
                f", settle {', '.join(rest)} as in any Git merge, commit, then merge again."
                if rest
                else ", commit, then merge again."
            )
        else:
            said += (
                f"Bring the branch up to date with {update}, settle the conflicts there as in "
                "any Git merge and commit, then merge again."
            )
        raise GitError(said)
    if into is None:
        _no_patch_left(repo, task, tree, branch)
    if branch == line.strip():
        _local_changes(repo, task, main, head, tree)
    identity = {} if tasks._has_identity(repo) else view.IDENTITY
    message = f"Merge branch '{task}'"
    commit = git(
        repo, "commit-tree", tree, "-p", head, "-p", tip, "-m", message, env=identity
    ).strip()

    # A branch that only fills bodies, adds units or adds list entries cannot undo what
    # another branch relies on, so it merges unchecked. A signature change can, from either
    # side: when this branch changes one, or when the main line changed one after this
    # branch began, so that the branch was written against the old one.
    ours = next((t for t in mine.tasks if t.name == task), None)
    edges = ours.edges if ours else []
    moved, moved_layout = statuses.edge_changes(repo, _began(repo, head, tip), head)
    reason = (
        f"it changes {_names(edges)}"
        if edges
        else f"{_names(moved)} changed on {_short(branch)} since it began"
        if moved
        else "asked for"
    )
    # A signature is compared as text, so a change of layout alone counts as a change. Say so
    # only when that is the likely cause: every changed signature differs in whitespace only.
    plain = set(ours.layout if ours else []) | set(moved_layout)
    layout = (
        " Only the layout of a signature changed, and a signature is compared as text, so that "
        "counts as a change (no format rule is built)."
        if (edges or moved) and set(edges) | set(moved) <= plain
        else ""
    )
    if not checked:
        note = "Tests skipped, as asked."
    elif into and not always and not within:
        # A plan with holes still open cannot pass a check. The rule is applied to the
        # plan as a whole when it merges into the main line.
        note = f"No tests needed: '{into}' is checked when it merges into the main line."
    elif not (edges or moved or always):
        note = "No tests needed: no signature changed."
    else:
        check = check or next(iter(statuses.first_look(repo)["check_commands"]), None)
        if check:
            _check(repo, task, commit, check, _short(branch), shared)
            note = f"Tests passed first (`{check}`): {reason}.{layout}"
        else:
            note = (
                f"Tests NOT run, though {reason}: no check command was found. "
                "Name one with --check."
            )

    try:
        git(repo, "update-ref", "-m", f"quilt: merge {task}", branch, commit, head)
    except GitError:
        raise GitError(
            f"{_short(branch)} moved while '{task}' was being checked. Nothing was merged. "
            "Run the merge again."
        ) from None
    attempt(main, "update-index", "-q", "--refresh")  # or unchanged files look changed
    if branch == line.strip() and attempt(main, "read-tree", "-m", "-u", head, commit)[0] != 0:
        # The files changed after the check above. The merge is taken back, so that the
        # checkout and the branch are never left out of step.
        attempt(repo, "update-ref", "-m", f"quilt: undo merge {task}", branch, head, commit)
        raise GitError(
            f"'{task}' was not merged: files in {main} changed while the merge was being made, "
            f"so the checkout could not be brought up to date. Nothing was merged. In {main}, "
            f"see them with `git status`, commit them or put them aside with `git stash`, then "
            f"run `git quilt merge {task}` again."
        )
    _finish(repo, task)
    moved = ""
    for old, new in renamed.items():
        for lock, _ in list(locks.held(repo).values()):
            if lock.surface == old and lock.by == locks.TASK:
                try:
                    locks.take(repo, lock.holder, [new])
                    locks.release(repo, lock.holder, old)
                    moved += f" {old} is now {new}; its assignment to '{lock.holder}' follows it."
                except GitError:
                    moved += (
                        f" {old} is now {new}. Assign it again with "
                        f"`git quilt assign --for {lock.holder} {new}`."
                    )
    return f"Merged '{task}' into {_short(branch)} as {commit[:8]}. {note}{moved}"


def _patch_rules(repo: str, task: str, head: str, tip: str) -> None:
    """A branch fills what it was given, and does not fill what was given to another."""
    held = locks.held(repo)
    given = patches.owners(held)
    at_tip = patches.find(repo, tip)
    unfilled = sorted(
        {m.id: m for m in at_tip if patches.owner(m, given) == task}.values(), key=lambda m: m.id
    )
    if unfilled:
        listed = ", ".join(f"{m.id} ({patches.where(repo, tip, m)})" for m in unfilled)
        raise GitError(
            f"'{task}' was to fill the patch {listed} and its marker is still there, so it is "
            f"not filled. Replace the stand-in body and delete the `{patches.WORD} ...` line, or "
            f"release it with `git quilt unlock --for {task}` if it is no longer wanted."
        )
    for said in patches.removed_from_others(repo, task, head, tip):
        raise GitError(said)


def _generated(paths: list[str]) -> str:
    return "is a generated file" if len(paths) == 1 else "are generated files"


def _local_changes(repo: str, task: str, main: str, head: str, tree: str) -> None:
    """Refuse, before merging, when the main checkout has edits to files the merge changes."""
    attempt(main, "update-index", "-q", "--refresh")
    changed = set(attempt(repo, "diff-tree", "-r", "-z", "--name-only", head, tree)[1].split("\0"))
    changed -= {""}
    edited = set(attempt(main, "diff-index", "-z", "--name-only", head)[1].split("\0"))
    fresh = set(attempt(main, "ls-files", "-z", "--others", "--exclude-standard")[1].split("\0"))
    clash = sorted(changed & (edited | fresh))
    if clash:
        stash = "git stash --include-untracked" if changed & fresh else "git stash"
        listed = ", ".join(clash[:5]) + (f" and {len(clash) - 5} more" if len(clash) > 5 else "")
        raise GitError(
            f"'{task}' was not merged: {main} has local changes to {listed}, which the merge "
            f"also changes. Nothing was merged. In {main}, commit them or put them aside with "
            f"`{stash}`, then run `git quilt merge {task}` again. `git stash pop` brings put-aside "
            "changes back."
        )


def _no_patch_left(repo: str, task: str, tree: str, branch: str) -> None:
    """The main line never carries an open patch."""
    left = patches.find(repo, tree)
    if left:
        listed = ", ".join(
            f"{m.id} ({patches.where(repo, tree, m)}"
            + (f", for {m.branch}" if m.branch else "")
            + ")"
            for m in left[:5]
        )
        raise GitError(
            f"'{task}' still has patches that are not filled: {listed}. The main line never "
            f"carries an open patch. Merge the branches that fill them first, or delete each "
            f"`{patches.WORD} ...` line if the patch is no longer wanted, then merge again."
        )


def _began(repo: str, head: str, tip: str) -> str:
    """The commit a branch was started from.

    Not the merge base: a branch that has merged its target into itself has a recent merge
    base, and would then look as if nothing had changed under it.
    """
    own = git(repo, "rev-list", "--first-parent", f"{head}..{tip}").split()
    code, parent = (
        attempt(repo, "rev-parse", "--verify", "--quiet", f"{own[-1]}^") if own else (1, "")
    )
    return parent.strip() if code == 0 else git(repo, "merge-base", head, tip).strip()


def _finish(repo: str, task: str) -> None:
    view.remove(repo, task)
    locks.release(repo, task)
    code, at = attempt(repo, "rev-parse", "--verify", "--quiet", tasks.ref(task))
    if code == 0:
        git(repo, "update-ref", "-d", tasks.ref(task), at.strip())


def _check(
    repo: str, task: str, commit: str, check: str, branch: str, shared: bool = False
) -> None:
    trial = f"quilt-merging-{task}"
    git(repo, "update-ref", tasks.ref(trial), commit)
    try:
        code, output = view.run_captured(
            repo, trial, ["sh", "-c", check], net=ports.SHARED if shared else ports.ALONE
        )
    finally:
        view.remove(repo, trial)
        attempt(repo, "update-ref", "-d", tasks.ref(trial))
    if code != 0:
        tail = "\n".join(output.rstrip().splitlines()[-30:])
        hint = ""
        if not shared and alone.needed_outside(output):
            hint = " " + alone.NEEDS_NETWORK.format(run=f"`git quilt merge {task} --shared`")
        fix = (
            f"Fix it on the branch: bring it up to date with `git quilt run {task} -- git merge "
            f"{branch}`, run the check there, and merge again."
        )
        if alone.missing_dependency(output):
            # The check runs on a fresh view of the merged result. That view shares the main
            # checkout's installed packages, not those the branch installed in its own view.
            fix = (
                "The output suggests a package that is not installed. The check runs in a fresh "
                "view of the merged result, which has the packages installed in "
                f"{view.main_checkout(repo)} and not those the branch installed in its own view. "
                "If the branch added a dependency, install it there with the project's own "
                f"install command, then merge again. Otherwise {fix[0].lower()}{fix[1:]}"
            )
        raise CheckFailed(
            f"'{task}' merges cleanly, and the check `{check}` then fails, so nothing was "
            f"merged.\n{tail}\n{fix}{hint}"
        )


def _merged_tree(repo: str, head: str, tip: str) -> tuple[str, list[str], list[str]]:
    """The merged tree, the paths that neither Git nor a kind rule could settle, and which of
    those are generated files."""
    code, out = attempt(
        repo, "merge-tree", "--write-tree", "--name-only", "--no-messages", head, tip
    )
    if code not in (0, 1):
        raise GitError(
            "This Git cannot merge without a checkout. Update Git to 2.38 or later, then run "
            "this again."
        )
    tree, *conflicted = out.strip().splitlines()
    if code == 0:
        return tree, [], []
    start = git(repo, "merge-base", head, tip).strip()
    fd, index = tempfile.mkstemp(prefix="quilt-index-")
    os.close(fd)
    os.unlink(index)
    env, unsettled, derived = {"GIT_INDEX_FILE": index}, [], []
    try:
        git(repo, "read-tree", tree, env=env)
        for path in conflicted:
            sides = [_blob(repo, at, path) for at in (head, start, tip)]
            united = _union(repo, path, sides)
            if united is None:
                unsettled.append(path)
                if file_kind(path, [side for side in sides if side is not None]) == DERIVED:
                    derived.append(path)
                continue
            mode = git(repo, "ls-tree", head, "--", path).split()[0]
            git(repo, "update-index", "--cacheinfo", f"{mode},{united},{path}", env=env)
        return git(repo, "write-tree", env=env).strip(), unsettled, derived
    finally:
        if os.path.exists(index):
            os.unlink(index)


def _blob(repo: str, at: str, path: str) -> bytes | None:
    code, sha = attempt(repo, "rev-parse", "--verify", "--quiet", f"{at}:{path}")
    return raw(repo, "cat-file", "blob", sha.strip()) if code == 0 else None


def _union(repo: str, path: str, sides: list[bytes | None]) -> str | None:
    """A list file merged as the union of both sides, or None when it is not a list."""
    if any(side is None for side in sides) or file_kind(path, sides) != LIST:
        return None
    with tempfile.TemporaryDirectory(prefix="quilt-merge-") as work:
        names = []
        for i, side in enumerate(sides):
            names.append(os.path.join(work, str(i)))
            with open(names[-1], "wb") as out:
                out.write(side)
        code, _ = attempt(repo, "merge-file", "--union", *names)
        if code < 0 or code > 127:
            return None
        with open(names[0], "rb") as merged:
            return git(repo, "hash-object", "-w", "--stdin", stdin=merged.read()).strip()


def _names(edges: list[str]) -> str:
    """Signatures as a person would say them: `clamp()`, not the path to it."""
    return ", ".join(f"{edge.rsplit('::', 1)[-1]}()" for edge in edges)


def _short(branch: str) -> str:
    return branch.removeprefix("refs/heads/")
