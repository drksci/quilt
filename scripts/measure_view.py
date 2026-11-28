"""Time the task-ref write and each kind of view. Run through scripts/measure-view.

`view size` is what `du` counts, which counts a clone's shared blocks again. `disk added` is the
change in the filesystem's own used space, which does not (it includes whatever else wrote there
in the same seconds, and a delayed write may land after it is read).
"""

from __future__ import annotations

import os
import platform
import statistics
import subprocess
import sys
import time

from quilt import task, view
from quilt.git import GitError, git

EDITS = 20


def timed(action) -> float:
    started = time.perf_counter()
    action()
    return time.perf_counter() - started


def size(path) -> int:
    done = subprocess.run(["du", "-sk", str(path)], capture_output=True, text=True, check=False)
    return int(done.stdout.split()[0]) // 1024 if done.stdout else 0


def disk_used(path) -> float:
    """Megabytes the filesystem holds in use. Unlike `du`, it does not count shared clones twice."""
    if hasattr(os, "sync"):
        os.sync()  # delayed allocation would otherwise be read before it lands
    done = os.statvfs(path)
    return (done.f_blocks - done.f_bfree) * done.f_frsize / 1e6


def filesystem(path) -> str:
    done = subprocess.run(["df", "-T", str(path)], capture_output=True, text=True, check=False)
    rows = done.stdout.splitlines()
    return rows[1].split()[1] if len(rows) > 1 else "unknown"


def main(argv: list[str]) -> int:
    if not argv:
        print("usage: scripts/measure-view /path/to/repo [command ...]", file=sys.stderr)
        return 2
    repo, command = argv[0], argv[1:] or ["true"]
    main_tree = view.main_checkout(repo)
    tracked = git(repo, "ls-files").splitlines()
    print(f"system     {platform.system()} {platform.release()} {platform.machine()}")
    print(f"filesystem {filesystem(main_tree)}")
    print(f"repository {main_tree.name} at {git(repo, 'rev-parse', '--short', 'HEAD').strip()}")
    print(f"tracked    {len(tracked)} files; checkout with dependencies {size(main_tree)} MB")
    print(f"command    {' '.join(command)}")

    target = "quilt-measure.txt"  # a new file, so the command still builds what it built before
    writes = [
        timed(lambda i=i: task.write(repo, "measure-write", target, f"edit {i}\n".encode()))
        for i in range(EDITS)
    ]
    git(repo, "update-ref", "-d", task.ref("measure-write"))
    print(f"\nwrite one edit to a task ref: median {1000 * statistics.median(writes):.0f} ms")

    print("\ntier       make view   first command   second command   view size   disk added")
    for tier in view.TIERS:
        name = f"measure-{tier}"
        try:
            task.write(repo, name, target, b"measured\n")
            before = disk_used(main_tree)
            made = timed(lambda name=name, tier=tier: view.materialise(repo, name, tier))
            first = timed(lambda name=name, tier=tier: view.run(repo, name, command, tier))
            second = timed(lambda name=name, tier=tier: view.run(repo, name, command, tier))
            used = size(view.views_dir(repo) / name)
            added = disk_used(main_tree) - before
            print(
                f"{tier:<9}  {made:8.3f} s   {first:11.3f} s   {second:12.3f} s   "
                f"{used:6d} MB   {added:7.1f} MB"
            )
        except GitError as error:
            print(f"{tier:<9}  stopped: {str(error).splitlines()[0]}")
        finally:
            view.remove(repo, name)
            git(repo, "update-ref", "-d", task.ref(name))
    dirty = git(repo, "status", "--porcelain").strip()
    print("\nmain checkout after: " + ("clean" if not dirty else "CHANGED\n" + dirty))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
