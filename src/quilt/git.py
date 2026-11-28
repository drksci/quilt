"""The few Git reads quilt needs, through the git command itself."""

from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass, field

NULL = "0" * 40


class GitError(Exception):
    """Git refused. The message says what to do next."""


@dataclass
class Change:
    path: str
    old: str | None
    new: str | None


@dataclass
class Commit:
    sha: str
    changes: list[Change] = field(default_factory=list)


def raw(
    repo: str, *args: str, stdin: bytes | None = None, env: dict[str, str] | None = None
) -> bytes:
    """Run git in a repository and return its output as bytes."""
    try:
        done = subprocess.run(
            ["git", "-C", repo, "-c", "core.quotePath=false", *args],
            capture_output=True,
            check=False,
            input=stdin,
            env={**os.environ, **env} if env else None,
        )
    except FileNotFoundError:
        raise GitError("git is not installed. Install Git, then run this again.") from None
    if done.returncode != 0:
        why = done.stderr.decode("utf-8", "replace").strip()
        if "not a git repository" in why:
            raise GitError(f"{repo} is not a Git repository. Run this inside one, or pass -C.")
        if (
            "ambiguous argument 'HEAD'" in why
            or "bad revision 'HEAD'" in why
            or "does not have any commits yet" in why
        ):
            raise GitError(
                "This repository has no commit yet. Make a first commit, then run this again."
            )
        if "unknown revision" in why or "bad revision" in why:
            raise GitError(f"Git does not know that revision. Check it with `git log`.\n{why}")
        raise GitError(why)
    return done.stdout


def git(
    repo: str, *args: str, stdin: bytes | None = None, env: dict[str, str] | None = None
) -> str:
    return raw(repo, *args, stdin=stdin, env=env).decode("utf-8", "replace")


def attempt(repo: str, *args: str, env: dict[str, str] | None = None) -> tuple[int, str]:
    """Run git where a non-zero exit is an answer and not a failure."""
    done = subprocess.run(
        ["git", "-C", repo, "-c", "core.quotePath=false", *args],
        capture_output=True,
        check=False,
        env={**os.environ, **env} if env else None,
    )
    return done.returncode, done.stdout.decode("utf-8", "replace")


def history(repo: str, rev: str, count: int) -> list[Commit]:
    """The last `count` non-merge commits reachable from rev, oldest first."""
    raw = git(
        repo,
        "log",
        "--no-merges",
        f"-n{count}",
        "--format=commit %H",
        "--raw",
        "--no-abbrev",
        "--no-renames",
        "--root",
        rev,
        "--",
    )
    commits: list[Commit] = []
    for line in raw.splitlines():
        if line.startswith("commit "):
            commits.append(Commit(line[7:]))
        elif line.startswith(":"):
            change = _change(line)
            if change:
                commits[-1].changes.append(change)
    commits.reverse()
    return commits


def changes(repo: str, old: str, new: str) -> list[Change]:
    """The files that differ between two commits."""
    raw_lines = git(repo, "diff-tree", "-r", "--raw", "--no-abbrev", "--no-renames", old, new)
    return [c for c in map(_change, raw_lines.splitlines()) if c]


def _change(line: str) -> Change | None:
    meta, _, path = line.partition("\t")
    old_mode, new_mode, old, new, _status = meta[1:].split()
    if "160000" in (old_mode, new_mode):  # a submodule pointer, not a file
        return None
    return Change(path, None if old == NULL else old, None if new == NULL else new)


def marked_generated(repo: str, rev: str, paths: set[str]) -> set[str]:
    """The paths the repository itself marks `linguist-generated` in .gitattributes."""
    if not paths:
        return set()
    try:
        raw = git(
            repo,
            "check-attr",
            "--source",
            rev,
            "-z",
            "--stdin",
            "linguist-generated",
            stdin="\0".join(sorted(paths)).encode() + b"\0",
        )
    except GitError:  # a Git before 2.40 cannot read attributes from a revision
        return set()
    fields = raw.split("\0")
    return {
        path
        for path, value in zip(fields[0::3], fields[2::3], strict=False)
        if value in ("set", "true")
    }


class Blobs:
    """Read blobs through one long-lived `git cat-file --batch`."""

    def __init__(self, repo: str):
        self._proc = subprocess.Popen(
            ["git", "-C", repo, "cat-file", "--batch"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
        )

    def read(self, sha: str) -> bytes:
        self._proc.stdin.write(sha.encode() + b"\n")
        self._proc.stdin.flush()
        head = self._proc.stdout.readline().split()
        if len(head) != 3:
            raise GitError(f"Git has no object {sha}. Fetch the full history, then run again.")
        data = self._proc.stdout.read(int(head[2]))
        self._proc.stdout.read(1)
        return data

    def close(self) -> None:
        self._proc.stdin.close()
        self._proc.wait()
