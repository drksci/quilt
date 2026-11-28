"""A view: a task's tree made real on disk, so that a command can run in it.

The task's ref is the truth and a view is a cache of it. A view is a linked
worktree whose files are not checked out but borrowed from the main checkout,
so untracked dependencies and build output come along. Three tiers, finest
first:

- overlay: an overlayfs mount over the main checkout and at its path, inside
  a user and mount namespace. Linux 5.11 or later. Only the command sees the
  mount; the written layer is kept between commands.
- clone: a copy-on-write copy of the main checkout. APFS on macOS, and Btrfs
  or XFS on Linux.
- checkout: a plain linked worktree. Correct everywhere, and it has no
  dependencies until the command installs them.

In each tier the tracked files are then reset to the task's commit, which
rewrites only the files that differ from the main checkout.

This is a prototype, built to measure how long a view takes to make.
"""

from __future__ import annotations

import contextlib
import os
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from . import task as tasks
from .git import GitError, git

OVERLAY, CLONE, CHECKOUT = "overlay", "clone", "checkout"
TIERS = (OVERLAY, CLONE, CHECKOUT)
# The copied index was written for other inodes. Size and time are enough to tell
# which files the reset has to rewrite.
QUIET_STAT = ("-c", "core.checkStat=minimal", "-c", "core.trustctime=false")
# Runs inside a user and mount namespace. The overlay is mounted on the main
# checkout's own path, so every absolute path recorded in a virtual environment
# or a build cache leads into the view. The real Git directory is bound to a
# second path first, because the overlay hides it.
MOUNT = (
    'mount --bind "$1" "$2" '
    '&& mount -t overlay overlay -o "lowerdir=$3,upperdir=$4,workdir=$5,userxattr" "$3" '
    '&& cd "$3" '
    '&& git -c core.checkStat=minimal -c core.trustctime=false reset -q --hard "$6" '
    '&& shift 6 && exec "$@"'
)


@dataclass
class View:
    task: str
    tier: str
    root: Path  # everything the view owns
    tree: Path  # where a command runs; for overlay, the main checkout's path inside the mount
    made_in: float | None = None  # seconds, when this call created the view


def main_checkout(repo: str) -> Path:
    top = git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir").strip()
    worktree = git(repo, "-C", top, "worktree", "list", "--porcelain").splitlines()[0]
    return Path(worktree.removeprefix("worktree "))


def views_dir(repo: str) -> Path:
    common = git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir").strip()
    return Path(common) / "quilt" / "views"


def pick(repo: str) -> str:
    """The finest tier this machine and filesystem support."""
    home = views_dir(repo)
    home.mkdir(parents=True, exist_ok=True)
    if _overlay_works(main_checkout(repo), home):
        return OVERLAY
    if _clone_works(main_checkout(repo), home):
        return CLONE
    return CHECKOUT


def materialise(repo: str, task: str, tier: str | None = None) -> View:
    """Make the task's view, or bring an existing one up to the task's last commit."""
    commit = tasks.tip(repo, task) or tasks.base(repo)
    root = views_dir(repo) / task
    marker = root / "tier"
    if marker.exists():
        view = _view(repo, task, marker.read_text().strip(), root)
        if tier in (None, view.tier):
            if view.tier != OVERLAY:  # an overlay is reset inside its mount, at each run
                _reset(view.tree, commit)
            return view
        remove(repo, task)
    tier = tier or pick(repo)
    if tier not in TIERS:
        raise GitError(f"'{tier}' is not a kind of view. Use one of: {', '.join(TIERS)}.")
    started = time.perf_counter()
    main = main_checkout(repo)
    view = _view(repo, task, tier, root)
    root.mkdir(parents=True, exist_ok=True)
    try:
        if tier == CHECKOUT:
            git(repo, "worktree", "add", "--quiet", "--detach", str(view.tree), commit)
        else:
            # A worktree with no files: `.git` here is a file, and in an overlay it
            # hides the main checkout's `.git` directory beneath it.
            held = root / "upper" if tier == OVERLAY else view.tree
            git(repo, "worktree", "add", "--quiet", "--detach", "--no-checkout", str(held), commit)
            index = git(str(held), "rev-parse", "--path-format=absolute", "--git-path", "index")
            shutil.copyfile(_index_of(main), index.strip())
            if tier == OVERLAY:
                (root / "work").mkdir()
            else:
                _clone_into(main, view.tree)
                _reset(view.tree, commit)
    except (GitError, OSError, subprocess.CalledProcessError) as error:
        remove(repo, task)
        raise GitError(
            f"Could not make a {tier} view: {error}\nTry a coarser one with --tier checkout."
        ) from None
    marker.write_text(tier + "\n")
    view.made_in = time.perf_counter() - started
    return view


def run(repo: str, task: str, argv: list[str], tier: str | None = None) -> int:
    """Run a command in the task's view and return its exit status."""
    return _spawn(repo, task, argv, tier).returncode


def run_captured(repo: str, task: str, argv: list[str], tier: str | None = None) -> tuple[int, str]:
    """Run a command in the task's view and return its exit status and its output."""
    done = _spawn(
        repo,
        task,
        argv,
        tier,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    return done.returncode, done.stdout.decode("utf-8", "replace")


def _spawn(repo: str, task: str, argv: list[str], tier: str | None, **pipes):
    view = materialise(repo, task, tier)
    if view.tier != OVERLAY:
        try:
            return subprocess.run(argv, cwd=view.tree, check=False, **pipes)
        except OSError as error:
            hint = (
                " A checkout view starts without dependencies: install them in it first."
                if view.tier == CHECKOUT
                else ""
            )
            raise GitError(
                f"Could not run {argv[0]} in the view: {error.strerror}.{hint}"
            ) from None
    commit = tasks.tip(repo, task) or tasks.base(repo)
    upper = view.root / "upper"
    common = git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir").strip()
    admin = git(str(upper), "rev-parse", "--path-format=absolute", "--git-dir").strip()
    pointer = upper / ".git"
    outside = pointer.read_text()
    with tempfile.TemporaryDirectory(prefix="quilt-git-") as bound:
        # Inside the mount the Git directory is reached through `bound`.
        pointer.write_text(f"gitdir: {bound}/{os.path.relpath(admin, common)}\n")
        paths = [common, bound, str(view.tree), str(upper), str(view.root / "work"), commit]
        try:
            mounted = ["unshare", "-Urm", "sh", "-c", MOUNT, "quilt", *paths, *argv]
            return subprocess.run(mounted, check=False, **pipes)
        finally:
            pointer.write_text(outside)


def tier_of(repo: str, task: str) -> str | None:
    """The kind of view a task has on disk, or None when it has none."""
    marker = views_dir(repo) / task / "tier"
    return marker.read_text().strip() if marker.exists() else None


def remove(repo: str, task: str) -> None:
    root = views_dir(repo) / task
    for held in (root / "upper", root / "tree"):
        if (held / ".git").exists():
            # If Git refuses, the directory goes below and the prune clears its record.
            with contextlib.suppress(GitError):
                git(repo, "worktree", "remove", "--force", str(held))
    work = root / "work" / "work"  # overlayfs leaves this without any permission bits
    if work.exists():
        work.chmod(0o700)
    shutil.rmtree(root, ignore_errors=True)
    git(repo, "worktree", "prune")


def _view(repo: str, task: str, tier: str, root: Path) -> View:
    return View(task, tier, root, main_checkout(repo) if tier == OVERLAY else root / "tree")


def _index_of(main: Path) -> str:
    return git(str(main), "rev-parse", "--path-format=absolute", "--git-path", "index").strip()


def _reset(tree: Path, commit: str) -> None:
    git(str(tree), *QUIET_STAT, "reset", "--quiet", "--hard", commit)


def _clone_command() -> list[str]:
    # -c on macOS asks for clonefile(2); GNU cp spells it --reflink.
    return ["cp", "-cRp"] if sys.platform == "darwin" else ["cp", "-Rp", "--reflink=always"]


def _clone_into(main: Path, tree: Path) -> None:
    entries = [str(entry) for entry in main.iterdir() if entry.name != ".git"]
    if not entries:
        return
    done = subprocess.run(
        [*_clone_command(), *entries, str(tree)], capture_output=True, check=False
    )
    if done.returncode != 0:
        why = done.stderr.decode("utf-8", "replace").strip().splitlines()
        raise GitError(why[0] if why else "this filesystem cannot clone files")


def _clone_works(main: Path, home: Path) -> bool:
    probe = home / ".probe"
    probe.write_text("x")
    try:
        done = subprocess.run(
            [*_clone_command(), str(probe), str(home / ".probe2")], capture_output=True, check=False
        )
        return done.returncode == 0
    finally:
        probe.unlink(missing_ok=True)
        (home / ".probe2").unlink(missing_ok=True)


def _overlay_works(main: Path, home: Path) -> bool:
    if sys.platform != "linux" or shutil.which("unshare") is None:
        return False
    with tempfile.TemporaryDirectory(dir=home) as scratch:
        for name in ("upper", "work", "merged"):
            os.mkdir(os.path.join(scratch, name))
        paths = [str(main), *(os.path.join(scratch, n) for n in ("upper", "work", "merged"))]
        probe = 'mount -t overlay overlay -o "lowerdir=$1,upperdir=$2,workdir=$3,userxattr" "$4"'
        done = subprocess.run(
            ["unshare", "-Urm", "sh", "-c", probe, "quilt", *paths],
            capture_output=True,
            check=False,
        )
        return done.returncode == 0
