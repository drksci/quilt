"""Locks: who may change a surface, kept as refs.

A lock is a ref under refs/quilt/locks/ that points at a small blob naming
the surface and its holder. Git creates a ref only if it does not exist, so
the ref is the lock and there is no server. The word and the commands follow
`git lfs lock`.

A lock does not stand in the way of an edit. It is reported when a command
in a view ends, and it stops a merge. A person can hold a lock on a unit, a
file or a directory, which keeps every branch from merging a change to it:
that is how a specification or a test is kept from being edited to fit the
code. A lock taken for a task reserves a unit for the branch that will fill
it, and may name a unit that does not exist yet.

A task's lock lapses when the task has been idle for a while, so a crashed
agent does not hold a unit forever. A person's lock does not lapse.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from dataclasses import asdict, dataclass

from . import task as tasks
from .git import NULL, Blobs, GitError, git
from .patches import PATCH

REFS = "refs/quilt/locks/"
TASK, PERSON, RELEASED = "task", "person", "released"
IDLE = int(os.environ.get("QUILT_LOCK_IDLE", 8 * 3600))  # seconds before a task's lock lapses


@dataclass(frozen=True)
class Lock:
    surface: str
    holder: str
    by: str  # TASK or PERSON
    since: int

    def covers(self, surface: str) -> bool:
        """A lock on a file covers its units, and one on a directory covers its files."""
        mine = self.surface
        return (
            surface == mine
            or surface.startswith(mine + "::")
            or surface.startswith(mine.rstrip("/") + "/")
        )

    def lapsed(self, last_seen: int) -> bool:
        return self.by == TASK and time.time() - max(self.since, last_seen) > IDLE


def last_seen(repo: str):
    """A function from a branch's name to when it last committed, as Unix seconds (0: never)."""

    def seen(holder: str) -> int:
        try:
            tip = tasks.tip(repo, holder) if holder else None
            return int(git(repo, "log", "-1", "--format=%ct", tip).strip()) if tip else 0
        except (GitError, ValueError):  # a holder that is no branch name
            return 0

    return seen


def span(seconds: int) -> str:
    """A length of time as a person says it: `8 h`, `3 s`."""
    for size, unit in ((86400, "d"), (3600, "h"), (60, "min")):
        if seconds >= size:
            return f"{seconds // size} {unit}"
    return f"{seconds} s"


def ref(surface: str) -> str:
    return REFS + hashlib.sha1(surface.encode()).hexdigest()


def held(repo: str) -> dict[str, tuple[Lock, str]]:
    """Every lock, by surface, with the object its ref points at."""
    listed = git(repo, "for-each-ref", "--format=%(objectname)", REFS).split()
    if not listed:
        return {}
    blobs, out = Blobs(repo), {}
    try:
        for sha in listed:
            lock = Lock(**json.loads(blobs.read(sha)))
            out[lock.surface] = (lock, sha)
    finally:
        blobs.close()
    return out


def take(repo: str, holder: str, surfaces: list[str], by: str = TASK, last_seen=None) -> None:
    """Lock every surface for the holder, or none of them.

    `last_seen` gives, for a task's name, when that task last committed.
    """
    existing = held(repo)
    made: list[tuple[str, str]] = []
    try:
        for surface in surfaces:
            blocker = next(
                (
                    (lock, sha)
                    for lock, sha in existing.values()
                    if (lock.covers(surface) or Lock(surface, "", by, 0).covers(lock.surface))
                    and (lock.holder, lock.by) != (holder, by)
                    and lock.by != RELEASED
                ),
                None,
            )
            old = NULL
            if surface in existing and existing[surface][0].by == RELEASED and by != RELEASED:
                old = existing[surface][1]  # a patch that was released can be given out again
            if blocker:
                lock, sha = blocker
                seen = last_seen(lock.holder) if last_seen and lock.by == TASK else 0
                if not lock.lapsed(seen) or lock.surface != surface:
                    raise GitError(_refusal(surface, lock, lock.lapsed(seen), by))
                old = sha  # a lapsed lock on this very surface is taken over
            if (
                surface in existing
                and existing[surface][0].holder == holder
                and existing[surface][0].by == by
                and not blocker
            ):
                continue
            body = json.dumps(asdict(Lock(surface, holder, by, int(time.time()))))
            blob = git(repo, "hash-object", "-w", "--stdin", stdin=body.encode()).strip()
            try:
                git(repo, "update-ref", ref(surface), blob, old)
            except GitError:
                now = held(repo).get(surface)
                raise GitError(
                    _refusal(surface, now[0])
                    if now
                    else f"{surface} could not be locked. Run the command again."
                ) from None
            made.append((surface, blob))
    except GitError:
        for surface, blob in made:
            git(repo, "update-ref", "-d", ref(surface), blob)
        raise


def release(repo: str, holder: str | None = None, surface: str | None = None) -> list[Lock]:
    """Drop one surface's lock, or all of a holder's. Returns what was dropped."""
    dropped = []
    for lock, sha in held(repo).values():
        if (surface is None or lock.surface == surface) and (
            holder is None or lock.holder == holder
        ):
            git(repo, "update-ref", "-d", ref(lock.surface), sha)
            dropped.append(lock)
    return dropped


def person(repo: str) -> str:
    try:
        return git(repo, "config", "user.name").strip() or "someone"
    except GitError:
        return os.environ.get("USER", "someone")


def _refusal(surface: str, lock: Lock, lapsed: bool = False, by: str = TASK) -> str:
    if surface.startswith(PATCH) and lock.by == TASK:
        return (
            f"The patch {surface.removeprefix(PATCH)} is assigned to '{lock.holder}'. Give it to "
            f"one fill only, or release it with `git quilt unlock --for {lock.holder}`."
        )
    surface = surface.removesuffix("::<top>")  # a file's loose text is shown as the file
    if not lock.covers(surface) and Lock(surface, "", lock.by, 0).covers(lock.surface):
        # The new surface holds one that is already taken: the same overlap, the other way round.
        held = f"locked by {lock.holder}" if lock.by == PERSON else f"assigned to '{lock.holder}'"
        free = (
            f"ask {lock.holder} to run `git quilt unlock {lock.surface}`"
            if lock.by == PERSON
            else f"release it with `git quilt unlock {lock.surface}`"
        )
        verb = "lock" if by == PERSON else "assign"
        return (
            f"{surface} cannot be {verb}ed as a whole: {lock.surface} in it is {held}. "
            f"{verb.capitalize()} the other functions in it one at a time, or {free} and then "
            f"{verb} {surface}."
        )
    where = surface if lock.surface == surface else f"{surface} (inside {lock.surface})"
    if lock.by == PERSON:
        return (
            f"{where} is locked by {lock.holder} and is not to be changed by any branch. "
            f"Leave it as it is and say what change you wanted, or ask {lock.holder} to run "
            f"`git quilt unlock {lock.surface}`."
        )
    if lapsed:
        return (
            f"{where} is assigned to '{lock.holder}', which has been idle for over "
            f"{span(IDLE)}, so the assignment has lapsed. Release it with `git quilt unlock "
            f"{lock.surface}` and assign it again."
        )
    return (
        f"{where} is assigned to '{lock.holder}'. Choose another function or file, or see that "
        f"branch's version with `git show {lock.holder}:{surface.partition('::')[0]}`."
    )
