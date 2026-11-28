"""A task is an ordinary branch that nobody has to check out.

Its work arrives as commits made in its view, by the agent or by quilt when a
command there ends. The functions here write and read a task without a view,
for a caller that has no shell: the file becomes a blob, a private index
turns the branch's last tree plus that blob into a new tree, and the branch
moves to a commit of it. The main checkout, its index and HEAD take no part.

A write is never refused. Whether two tasks have changed the same unit, or a
task has changed something a person locked, is reported after the write and
settled when the task merges.

This is a prototype.
"""

from __future__ import annotations

import os
import re
import tempfile

from .git import NULL, GitError, attempt, git, raw

REFS = "refs/heads/"
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
IDENTITY = {  # used only where the repository has no identity configured
    "GIT_AUTHOR_NAME": "quilt",
    "GIT_AUTHOR_EMAIL": "quilt@localhost",
    "GIT_COMMITTER_NAME": "quilt",
    "GIT_COMMITTER_EMAIL": "quilt@localhost",
}


def ref(task: str) -> str:
    if not NAME.fullmatch(task) or task.endswith((".lock", ".")) or ".." in task:
        raise GitError(
            f"'{task}' cannot name a task's branch here. Use letters, digits, dots, dashes "
            "and underscores."
        )
    return REFS + task


def tip(repo: str, task: str) -> str | None:
    """The task's last commit, or None before its first edit."""
    if not task:
        return None
    try:
        return git(repo, "rev-parse", "--verify", "--quiet", ref(task) + "^{commit}").strip()
    except GitError as error:
        if str(error):
            raise
        return None


def parent(repo: str, task: str) -> str | None:
    """The local branch a task was started from and merges into, if it has one."""
    code, remote = attempt(repo, "config", "--get", f"branch.{task}.remote")
    if code != 0 or remote.strip() != ".":
        return None
    code, merges = attempt(repo, "config", "--get", f"branch.{task}.merge")
    name = merges.strip().removeprefix(REFS)
    return name if code == 0 and tip(repo, name) else None


def base(repo: str) -> str:
    try:
        return git(repo, "rev-parse", "--verify", "--quiet", "HEAD^{commit}").strip()
    except GitError:
        raise GitError(
            "This repository has no commit yet. Make a first commit, then run this again."
        ) from None


def read(repo: str, task: str, path: str) -> bytes:
    """A file as the task sees it: its own branch over HEAD."""
    at = tip(repo, task) or base(repo)
    try:
        return raw(repo, "cat-file", "blob", f"{at}:{_inside(path)}")
    except GitError:
        raise GitError(
            f"{path} does not exist for task '{task}'. List its files with "
            f"`git ls-tree -r --name-only {at[:12]}`."
        ) from None


def write(repo: str, task: str, path: str, data: bytes | None) -> str:
    """Commit one file's new content (None removes it) to the task. Returns the commit."""
    path = _inside(path)
    name = ref(task)
    old = tip(repo, task)
    parent = old or base(repo)
    fd, index = tempfile.mkstemp(prefix="quilt-index-")
    os.close(fd)
    os.unlink(index)  # Git wants to create the index itself
    env = {"GIT_INDEX_FILE": index}
    try:
        git(repo, "read-tree", parent, env=env)
        if data is None:
            git(repo, "update-index", "--force-remove", "--", path, env=env)
        else:
            blob = git(repo, "hash-object", "-w", "--stdin", stdin=data).strip()
            was = git(repo, "ls-files", "-s", "--", path, env=env).split()
            mode = was[0] if was else "100644"
            git(repo, "update-index", "--add", "--cacheinfo", f"{mode},{blob},{path}", env=env)
        tree = git(repo, "write-tree", env=env).strip()
    finally:
        if os.path.exists(index):
            os.unlink(index)
    if tree == git(repo, "rev-parse", f"{parent}^{{tree}}").strip():
        return parent  # nothing changed, so there is nothing to commit
    identity = {} if _has_identity(repo) else IDENTITY
    commit = git(
        repo, "commit-tree", tree, "-p", parent, "-m", f"quilt: edit {path}", env=identity
    ).strip()
    try:
        git(repo, "update-ref", "-m", "quilt: edit", name, commit, old or NULL)
    except GitError:
        raise GitError(
            f"Task '{task}' moved while {path} was being written, so the edit was not "
            "recorded. Read the file again and repeat the edit."
        ) from None
    return commit


def _inside(path: str) -> str:
    parts = path.replace(os.sep, "/").split("/")
    if path.startswith("/") or ".." in parts or ".git" in parts or not path:
        raise GitError(
            f"'{path}' is not a path inside the repository. Give it relative to the root."
        )
    return "/".join(p for p in parts if p not in ("", "."))


def _has_identity(repo: str) -> bool:
    try:
        git(repo, "var", "GIT_COMMITTER_IDENT", env={"GIT_COMMITTER_NAME": ""})
    except GitError:
        return False
    return True
